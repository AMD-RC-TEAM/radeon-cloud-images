#!/bin/bash
set -euo pipefail
. "$(dirname "$0")/smoke_lib.sh"

python3 /usr/local/libexec/ai-academy/check_image_content.py
[[ $(printenv SHELL) == /bin/bash ]] || { echo "FAIL: JupyterLab terminals need SHELL=/bin/bash"; exit 1; }
echo "Jupyter terminal shell: $SHELL"
[[ -s /opt/pip-freeze-before.txt && -s /opt/pip-versions-before.txt ]] || {
    echo "FAIL: missing pre-install Python package snapshots"
    exit 1
}
jupyterlab_fast_path
openssh_baked
no_in_image_welcome

# The HIP conversion and programming labs use these tools from the notebook kernel.
command -v hipify-perl
hipcc --version

python3 - <<'PY'
import importlib.metadata as metadata
from pathlib import Path
import platform
import subprocess
import sys

import ipykernel
import ipywidgets
import torch
import transformers
import triton
import vllm

# Include packages installed from direct URLs, which pip freeze reports as URLs.
def versions(output):
    return dict(line.split("==", 1) for line in output.splitlines())

before = versions(Path("/opt/pip-versions-before.txt").read_text())
after = versions(subprocess.check_output(
    [sys.executable, "-m", "pip", "--disable-pip-version-check", "list", "--format=freeze"],
    text=True,
))
changed = [name for name, version in before.items() if after.get(name) != version]
assert not changed, f"the Jupyter layer changed base package versions: {changed}"
print(f"Python package versions: all {len(before)} base packages preserved")

assert torch.version.hip and torch.cuda.is_available(), "PyTorch needs a ROCm GPU"
assert torch.cuda.device_count() == 1, "Expected a single GPU for the smoke test"
props = torch.cuda.get_device_properties(0)
assert props.gcnArchName.split(":")[0] == "gfx1100", props.gcnArchName
matrix = torch.arange(16, dtype=torch.float32, device="cuda").reshape(4, 4)
result = matrix @ matrix.T
torch.testing.assert_close(result.cpu(), matrix.cpu() @ matrix.cpu().T)
print(f"PyTorch matrix multiplication OK on {props.name} ({props.gcnArchName})")
print(f"Python {platform.python_version()}, PyTorch {torch.__version__}, HIP {torch.version.hip}")
for package in ("vllm", "transformers", "triton", "jupyter-server", "jupyterlab", "ipykernel", "ipywidgets"):
    print(f"{package} {metadata.version(package)}")
PY

torch_gemm_floor
echo "SMOKE PASS"
