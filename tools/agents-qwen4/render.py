"""Render an Agents pod patch from an existing A1 deployment without contacting the cluster."""
import argparse
import json
from pathlib import Path

IMAGE = "sha256:98b164a47d4415474d91f09dceac3ee7e7968f5d08c3df29130713f580dbd1d2"
CACHE = "/opt/agents4-cache"


def render(patch, ready):
    if not ready.is_absolute() or ".." in ready.parts or ready.name != "ready":
        raise ValueError("Specify the absolute path of the published ready directory")
    target = patch["image_patches"][IMAGE]
    container = target["container"]
    mounts = container["volumeMounts"]
    volumes = target["pod"]["volumes"]
    if container.get("command") != ["/opt/agents4/workspace.sh"]:
        raise ValueError("Expected the original Qwen4 A1 entrypoint")
    if not any(m["mountPath"] == "/model-mounts/agents-a1-test" and m.get("readOnly") for m in mounts):
        raise ValueError("The A1 weights must already be mounted read-only")
    if any(item["name"] == "q4-ready" for item in mounts + volumes) or any(m["mountPath"] == CACHE for m in mounts):
        raise ValueError("Cache mount already in use")
    entry = Path(__file__).with_name("workspace.sh").read_text(encoding="utf-8")
    volumes.append({"name": "q4-ready", "hostPath": {"path": str(ready), "type": "Directory"}})
    mounts.append({"name": "q4-ready", "mountPath": CACHE, "readOnly": True})
    container["command"] = ["/bin/bash", "-ec", entry]
    return patch


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("patch", type=Path)
    parser.add_argument("ready", type=Path)
    args = parser.parse_args()
    print(json.dumps(render(json.loads(args.patch.read_bytes()), args.ready), indent=2))
