"""Download and unpack the SGLang source tarball for a commit or release tag (build-time only).

    python3 fetch_sglang_src.py <commit-sha | version> <dest>

From GITHUB_MIRROR (a build ARG: the team's github.com proxy, which serves github.com's paths) first when it is set,
then codeload.github.com. Each is retried because single connections to github.com from the build cluster drop
intermittently.
"""
import io, os, re, sys, tarfile, time, urllib.request

version, dest = sys.argv[1], sys.argv[2]
ref = version if re.fullmatch(r"[0-9a-f]{40}", version) else f"refs/tags/v{version}"
mirror = os.environ.get("GITHUB_MIRROR", "").rstrip("/")
urls = ([f"{mirror}/sgl-project/sglang/archive/{ref}.tar.gz"] if mirror else []) + \
    [f"https://codeload.github.com/sgl-project/sglang/tar.gz/{ref}"]
data = None
for url in urls:
    for attempt in range(max(2, 6 // len(urls))):
        try:
            data = urllib.request.urlopen(url, timeout=120).read()
            break
        except Exception as e:  # noqa: BLE001 -- retry any network error
            print(f"attempt {attempt + 1} for {url} failed: {e}", flush=True)
            time.sleep(20)
    if data is not None:
        break
if data is None:
    sys.exit(f"could not download sglang {version}")
with tarfile.open(fileobj=io.BytesIO(data)) as t:
    root = t.getnames()[0].split("/")[0]
    t.extractall(os.path.dirname(dest), filter="data")
os.rename(os.path.join(os.path.dirname(dest), root), dest)
print(f"sglang {version} source: {len(data)} bytes -> {dest}")
