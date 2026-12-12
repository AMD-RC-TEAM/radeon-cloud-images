#!/bin/bash
# Smoke for the local inpainting workshop image on one W7900D. The ~32 GB of models are not in the image (a mount or the
# notebook's download provides them), so this checks what a launch needs before the models: JupyterLab's fast path,
# sshd, the GPU, ComfyUI with the workflow's custom nodes loaded, the WebUI, and matmul speed.
set -euo pipefail
. "$(dirname "$0")/smoke_lib.sh"
jupyterlab_fast_path
openssh_baked
no_in_image_welcome
grep -m1 -E 'gfx11[0-9]{2}' <<<"$(rocminfo)"
python3 -c 'import torch; print("torch", torch.__version__, "hip", torch.version.hip); assert torch.cuda.is_available() and torch.version.hip'

cd /opt/ComfyUI
(python3 main.py --listen 127.0.0.1 --port 8188 >/tmp/comfyui.log 2>&1 &)
for i in $(seq 1 100); do curl -sf http://127.0.0.1:8188/system_stats >/dev/null && break; sleep 3; done
curl -sf http://127.0.0.1:8188/system_stats >/dev/null || { tail -40 /tmp/comfyui.log; echo "FAIL: ComfyUI did not start on 8188"; exit 1; }
! grep -q "IMPORT FAILED" /tmp/comfyui.log || { grep -A3 "IMPORT FAILED" /tmp/comfyui.log; echo "FAIL: a node failed to import"; exit 1; }
! grep -qE "Enabled pinned memory|Using async weight offloading|DynamicVRAM support detected and enabled" /tmp/comfyui.log || { grep -E "pinned memory|async weight|DynamicVRAM" /tmp/comfyui.log; echo "FAIL: ComfyUI started with pinned memory, async offload or dynamic VRAM"; exit 1; }
echo "ComfyUI on 8188 with the custom nodes loaded and the memory defaults off"

# one_click_start.sh checks every node type of workflow.json (validate_setup.py), then starts the WebUI on 7860.
cd /opt/local-inpainting
./one_click_start.sh --webui-only --no-tunnel
curl -sf http://127.0.0.1:7860/ >/dev/null || { tail -40 .runtime/logs/app.log; echo "FAIL: the WebUI did not answer on 7860"; exit 1; }
echo "WebUI on 7860"
./stop.sh >/dev/null 2>&1 || true
pkill -f "main.py --listen" || true
torch_gemm_floor   # fp32/bf16 matmul speed with the image defaults (TORCH_BLAS_PREFER_HIPBLASLT=0)
echo "SMOKE PASS"
