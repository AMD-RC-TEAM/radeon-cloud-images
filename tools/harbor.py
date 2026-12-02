"""Minimal Harbor v2 API client (pull/API host is internal; credentials come from a docker config file)."""
import base64, json, os, urllib.error, urllib.parse, urllib.request

# The registry addresses are not in this public repository: CI passes them as secrets (RC_REGISTRY_PULL / _PUSH,
# each "<host:port>/<project>"). The API is served on the pull host unless HARBOR_API says otherwise.
REGISTRY_HOSTS = [r.split("/")[0] for r in (os.environ.get("RC_REGISTRY_PULL", ""), os.environ.get("RC_REGISTRY_PUSH", "")) if r]
API = os.environ.get("HARBOR_API") or (f"http://{REGISTRY_HOSTS[0]}" if REGISTRY_HOSTS else "")
if API:   # a caller that sets only HARBOR_API (ops' catalog tooling does) still finds its credentials
    REGISTRY_HOSTS.append(API.split("://")[-1].split("/")[0])
PROJECT = os.environ.get("HARBOR_PROJECT", "radeon-cloud-global")


def _auth():
    cfg = json.load(open(os.path.join(os.environ.get("DOCKER_CONFIG", os.path.expanduser("~/.docker")), "config.json")))
    for host, v in cfg.get("auths", {}).items():
        if host.split("://")[-1] in REGISTRY_HOSTS:
            return v.get("auth") or base64.b64encode(f"{v['username']}:{v['password']}".encode()).decode()
    raise SystemExit("no Harbor credentials in docker config")


def call(method, path, body=None):
    if not API:
        raise SystemExit("RC_REGISTRY_PULL (or HARBOR_API) is not set: the registry address comes from CI secrets")
    req = urllib.request.Request(API + path, method=method, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Authorization": "Basic " + _auth(), "Accept": "application/json",
                                          "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            raw = r.read()
            return r.status, (json.loads(raw) if raw[:1] in (b"{", b"[") else raw)
    except urllib.error.HTTPError as e:
        return e.code, e.read()[:300]


# Every call takes an optional Harbor project; None means PROJECT (the default project of all images). An image can
# keep its build, release and artifact repositories in another project (image.yaml registry_project, see release.py).
def _repo(name, project=None):
    return f"/api/v2.0/projects/{project or PROJECT}/repositories/" + urllib.parse.quote(urllib.parse.quote(name, safe=""), safe="")


def artifact(repo, ref, project=None):
    st, body = call("GET", _repo(repo, project) + "/artifacts/" + urllib.parse.quote(ref, safe=":"))
    return body if st == 200 else None


def copy(dst_repo, src_repo, digest, project=None):
    """Copy src_repo@digest into dst_repo, both in `project`."""
    st, body = call("POST", _repo(dst_repo, project) + "/artifacts?from=" + urllib.parse.quote(f"{project or PROJECT}/{src_repo}@{digest}", safe=""))
    if st not in (200, 201, 409):
        raise SystemExit(f"harbor copy {src_repo}@{digest} -> {dst_repo}: {st} {body}")


def tag(repo, digest, name, project=None):
    """Point tag `name` at `digest` (deletes it from its old artifact first)."""
    old = artifact(repo, name, project)
    if old and old.get("digest") == digest:
        return
    if old:
        call("DELETE", _repo(repo, project) + f"/artifacts/{old['digest']}/tags/{urllib.parse.quote(name)}")
    st, body = call("POST", _repo(repo, project) + f"/artifacts/{digest}/tags", {"name": name})
    if st not in (200, 201):
        raise SystemExit(f"harbor tag {repo}:{name} -> {digest}: {st} {body}")
