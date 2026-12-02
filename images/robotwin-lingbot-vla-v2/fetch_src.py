#!/usr/bin/env python3
"""Download one GitHub source snapshot at a full commit, with retries.

From GITHUB_MIRROR (a build ARG: the team's github.com proxy, which serves github.com's paths) first when it is set,
then codeload.github.com.
"""

import os
import re
import shutil
import sys
import tarfile
import tempfile
import time
import urllib.request
from pathlib import Path


def main() -> None:
    if len(sys.argv) != 4:
        raise SystemExit("usage: fetch_src.py <owner/repo> <40-hex commit> <destination>")
    repo, commit, target = sys.argv[1:]
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo):
        raise SystemExit("expected owner/repo")
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise SystemExit("expected a full commit")

    dest = Path(target)
    dest.parent.mkdir(parents=True, exist_ok=True)
    mirror = os.environ.get("GITHUB_MIRROR", "").rstrip("/")
    urls = ([f"{mirror}/{repo}/archive/{commit}.tar.gz"] if mirror else []) + [
        f"https://codeload.github.com/{repo}/tar.gz/{commit}"]
    tries = [(url, attempt) for url in urls for attempt in range(1, max(2, 5 // len(urls)) + 1)]
    for number, (url, attempt) in enumerate(tries, 1):
        try:
            with tempfile.TemporaryDirectory(prefix="src-", dir=dest.parent) as temporary:
                archive = Path(temporary) / "source.tar.gz"
                request = urllib.request.Request(url, headers={"User-Agent": "radeon-cloud-image-build/1.0"})
                with urllib.request.urlopen(request, timeout=120) as response, archive.open("wb") as output:
                    shutil.copyfileobj(response, output, 8 * 2**20)
                with tarfile.open(archive) as source:
                    root = source.getmembers()[0].name.split("/", 1)[0]
                    source.extractall(temporary, filter="tar")
                if dest.is_dir() and not any(dest.iterdir()):
                    dest.rmdir()  # A Git submodule may be represented by an empty directory.
                Path(temporary, root).rename(dest)
            print(f"{repo}@{commit[:12]} -> {dest}")
            return
        except Exception as error:  # Retry the build cluster's intermittent GitHub connection failures.
            print(f"{repo}@{commit[:12]} attempt {attempt} from {url.split('/')[2]} failed: {error}", flush=True)
            if number < len(tries):
                time.sleep(15)
    raise SystemExit(f"could not download {repo}@{commit}")


if __name__ == "__main__":
    main()
