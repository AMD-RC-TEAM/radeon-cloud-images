"""Radeon Cloud defaults for ComfyUI's memory handling, applied at build time to comfy/cli_args.py.

ComfyUI turns on pinned host memory (cudaHostRegister on model weights) and async weight offload by default on AMD.
Under RAM pressure it unregisters pins of models that are in use, while copies may be in flight; on the W7900D
driver, a copy engine writing into host pages that are no longer mapped triggers a full GPU reset (11-30, three
resets from one ComfyUI tenant). With both features off ComfyUI uses plain host memory and synchronous copies;
amdgpu-multigpu measured no speed cost on LTX-Video 2B (22-24 s per job either way).

Dynamic VRAM (comfy-aimdo, on by default with ROCm >= 7.14) is off too: it uses the HIP virtual-memory API, and the
ROCm 7.14.1 runtime in this image lacks the ROCr fix rocm-systems 1e0287ee (in ROCm 10.1), so under VRAM eviction
pressure a warm ComfyUI returns black / NaN images from the third generation on (ComfyUI #15452/#16337, reproduced by
amdgpu-multigpu 12-01). Costs some speed (LTX-Video 2B: 30-34 s vs 22-24 s per job); remove once the runtime has the fix.

The defaults are set in the argument parser itself, so they apply however ComfyUI is started (`comfyui-start`,
`python3 main.py`, a notebook). RC_COMFYUI_UPSTREAM_MEMORY=1 restores ComfyUI's own defaults.

    python3 rc_memory_defaults.py /opt/ComfyUI/comfy/cli_args.py
"""
import sys

ANCHOR = "if comfy.options.args_parsing:\n"
BLOCK = (
    "# Radeon Cloud (images/comfyui/rc_memory_defaults.py): pinned host memory, async weight offload and dynamic VRAM off by default.\n"
    "import os as _rc_os\n"
    "if _rc_os.environ.get(\"RC_COMFYUI_UPSTREAM_MEMORY\") != \"1\":\n"
    "    parser.set_defaults(disable_pinned_memory=True, disable_async_offload=True, disable_dynamic_vram=True)\n\n"
)

path = sys.argv[1]
src = open(path).read()
if "RC_COMFYUI_UPSTREAM_MEMORY" in src:
    sys.exit(f"{path}: already patched")
if src.count(ANCHOR) != 1 or "--disable-pinned-memory" not in src or "--disable-async-offload" not in src or "--disable-dynamic-vram" not in src:
    sys.exit(f"{path}: expected one '{ANCHOR.strip()}' and both flags; ComfyUI changed, update this script")
open(path, "w").write(src.replace(ANCHOR, BLOCK + ANCHOR))
print(f"{path}: pinned memory, async offload and dynamic VRAM off by default")
