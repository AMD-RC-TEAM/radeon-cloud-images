#!/usr/bin/env python3
"""The Agents images share one Agents layer: check that the copies are identical.

  check_agents_shared.py

Every images/agents-* folder (agents-cpu and one per model) installs the same supervisor, harnesses, SSH server and packages,
and one Agents release uses all of them. tools/release.py sends the flat files of one image folder as the build context
(no subfolders, nothing from outside the folder), so the files of that layer cannot live in one place: each image has
its own copy. This check (PR check, `validate`) fails when
  - there are fewer than two such folders,
  - one of the shared files differs between the folders, or
  - the Dockerfile lines that pin the layer (harness versions, Node.js, the registries, the supervisor artifact and the
    COPY/RUN lines of add_agents.sh) differ.
"""
import hashlib, os, re, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
IMAGES = sorted(d for d in os.listdir(os.path.join(ROOT, "images"))
                if d.startswith("agents-") and os.path.isfile(os.path.join(ROOT, "images", d, "Dockerfile")))
FILES = ["add_agents.sh", "add_openssh.sh", "add_packages.sh", "fetch.py", "npm-agents.package.json",
         "npm-agents.package-lock.json", "npm-dsh.package.json", "npm-dsh.package-lock.json",
         "npm-workbuddy.package.json", "npm-workbuddy.package-lock.json"]
PINS = re.compile(r"^(ARG (CLAUDE_VERSION|CODEX_VERSION|OPENCODE_VERSION|CODEBUDDY_VERSION|DSH_VERSION|NODE_VERSION|NODE_SHA256|NODE_MIRROR|"
                  r"NPM_REGISTRY|SUPERVISOR_SHA256|APT_MIRROR|AGENTS_PIP_INDEX_URL)=.*"
                  r"|COPY --from=rc-artifacts/agents-supervisor@.*"
                  r"|COPY add_agents\.sh .*"
                  r"|RUN .*add_agents\.sh.*"
                  r"|CMD .*)$", re.M)


def sha(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def pins(image):
    with open(os.path.join(ROOT, "images", image, "Dockerfile")) as f:
        return [m.group(0) for m in PINS.finditer(f.read())]


def main():
    bad = []
    for name in FILES:
        sums = {image: sha(os.path.join(ROOT, "images", image, name)) for image in IMAGES}
        if len(set(sums.values())) != 1:
            bad.append(f"{name} differs: " + ", ".join(f"{i} {s[:12]}" for i, s in sums.items()))
    if len(IMAGES) < 2:
        bad.append(f"expected at least two images/agents-* folders, found {IMAGES}")
    first = pins(IMAGES[0]) if IMAGES else []
    if len(first) < 13:
        bad.append(f"{IMAGES[0] if IMAGES else 'images/agents-*'}/Dockerfile: found only {len(first)} of the Agents layer's lines")
    for other in IMAGES[1:]:
        for line in sorted(set(first) ^ set(pins(other))):
            bad.append(f"Dockerfile line in only one of {IMAGES[0]} and {other}: {line}")
    for line in bad:
        print("FAIL: " + line)
    if bad:
        sys.exit(1)
    print(f"agents images: {len(FILES)} shared files and {len(first)} Dockerfile lines are the same in {', '.join(IMAGES)}")


if __name__ == "__main__":
    main()
