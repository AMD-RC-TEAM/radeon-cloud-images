"""Build-time downloads with retries (connections from the build cluster to github.com drop intermittently).

    python3 fetch.py src  <owner/repo> <40-hex commit> <dest dir>     # GitHub source tarball via codeload
    python3 fetch.py file <sha256> <dest file> <url> [<url> ...]      # first URL that works, checked against sha256
"""
import hashlib, os, re, shutil, sys, tarfile, time, urllib.request

UA = {"User-Agent": "xgoduck-supermimic-workshop-image-build/1.0"}
TIMEOUT = 180


def download(url, out, attempts=6):
    """One stream, restarted from the beginning on failure."""
    for attempt in range(1, attempts + 1):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=TIMEOUT) as r, \
                    open(out, "wb") as f:
                shutil.copyfileobj(r, f, 8 * 2**20)
            return True
        except Exception as e:  # noqa: BLE001 -- retry any network error
            print(f"attempt {attempt} for {url} failed: {e}", flush=True)
            time.sleep(20)
    return False


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(8 * 2**20), b""):
            h.update(block)
    return h.hexdigest()


kind = sys.argv[1] if len(sys.argv) > 1 else ""
if kind == "src":
    repo, commit, dest = sys.argv[2:5]
    assert re.fullmatch(r"[0-9a-f]{40}", commit), "pin a full commit"
    tmp = dest.rstrip("/") + ".tar.gz"
    if not download(f"https://codeload.github.com/{repo}/tar.gz/{commit}", tmp):
        sys.exit(f"could not download {repo}@{commit}")
    parent = os.path.dirname(dest.rstrip("/")) or "."
    os.makedirs(parent, exist_ok=True)
    with tarfile.open(tmp) as t:
        root = t.getnames()[0].split("/")[0]
        t.extractall(parent, filter="data")
    os.rename(os.path.join(parent, root), dest)
    os.remove(tmp)
    print(f"{repo}@{commit[:12]} -> {dest}")
elif kind == "file":
    digest, out, urls = sys.argv[2], sys.argv[3], sys.argv[4:]
    for url in urls:
        if download(url, out, max(2, 6 // len(urls))) and sha256(out) == digest:
            print(f"{os.path.basename(out)}: {os.path.getsize(out)} bytes, sha256 ok ({url.split('/')[2]})")
            break
        print(f"{url}: download failed or sha256 mismatch", flush=True)
    else:
        sys.exit(f"could not get {os.path.basename(out)} with sha256 {digest}")
else:
    sys.exit(__doc__)
