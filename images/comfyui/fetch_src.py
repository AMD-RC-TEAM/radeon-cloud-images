"""Download a pinned GitHub source tarball at build time, with retries (connections to github.com from the build
cluster drop intermittently).

    python3 fetch_src.py tar <owner/repo> <40-hex commit> <dest dir>

From GITHUB_MIRROR (a build ARG: the team's github.com proxy, which serves github.com's paths) first when it is set,
then codeload.github.com.
"""
import io, os, re, sys, tarfile, time, urllib.request


def get(urls):
    for url in urls:
        for attempt in range(max(2, 6 // len(urls))):
            try:
                return urllib.request.urlopen(url, timeout=180).read()
            except Exception as e:  # noqa: BLE001 -- retry any network error
                print(f"attempt {attempt + 1} for {url} failed: {e}", flush=True)
                time.sleep(20)
    sys.exit(f"could not download {urls[-1]}")


kind = sys.argv[1]
if kind == "tar":
    repo, commit, dest = sys.argv[2:5]
    assert re.fullmatch(r"[0-9a-f]{40}", commit), "pin a full commit"
    mirror = os.environ.get("GITHUB_MIRROR", "").rstrip("/")
    data = get(([f"{mirror}/{repo}/archive/{commit}.tar.gz"] if mirror else []) +
               [f"https://codeload.github.com/{repo}/tar.gz/{commit}"])
    parent = os.path.dirname(dest.rstrip("/")) or "."
    os.makedirs(parent, exist_ok=True)
    with tarfile.open(fileobj=io.BytesIO(data)) as t:
        root = t.getnames()[0].split("/")[0]
        t.extractall(parent, filter="data")
    os.rename(os.path.join(parent, root), dest)
    print(f"{repo}@{commit[:12]}: {len(data)} bytes -> {dest}")
else:
    sys.exit(__doc__)
