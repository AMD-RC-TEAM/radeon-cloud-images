#!/bin/bash
set -euo pipefail
. "$(dirname "$0")/smoke_lib.sh"

python3 /usr/local/libexec/ai-academy/check_image_content.py
[[ $(printenv SHELL) == /bin/bash ]] || { echo "FAIL: JupyterLab terminals need SHELL=/bin/bash"; exit 1; }
echo "Jupyter terminal shell: $SHELL"
jupyterlab_fast_path
openssh_baked
no_in_image_welcome

# The HIP conversion and programming labs use these tools from the notebook kernel.
command -v hipify-perl
hipcc --version

python3 - <<'PY'
import torch
import transformers
import triton

assert torch.version.hip and torch.cuda.device_count() == 1, "expected one ROCm GPU"
arch = torch.cuda.get_device_properties(0).gcnArchName
assert arch.split(":")[0] == "gfx1100", f"expected gfx1100, got {arch}"
matrix = torch.tensor([[1., 2.], [3., 4.]], device="cuda")
torch.testing.assert_close((matrix @ matrix).cpu(), torch.tensor([[7., 10.], [15., 22.]]))
print(f"{arch}, torch {torch.__version__}, Triton {triton.__version__}, Transformers {transformers.__version__}")
PY

torch_gemm_floor
echo "SMOKE PASS"
