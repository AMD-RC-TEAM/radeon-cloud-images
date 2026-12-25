#!/bin/bash
# Smoke for the local inpainting workshop image on one W7900D. The workshop (notebook, WebUI, workflow and scripts) comes
# from the template's clone of the workshop repository and the ~32 GB of models from a mount or the notebook's download,
# so this checks what the image provides: JupyterLab's fast path, sshd, the GPU, the WebUI's Python packages, ComfyUI
# with the workflow's custom nodes loaded, one GPU inference through ComfyUI's API, and matmul speed.
set -euo pipefail
. "$(dirname "$0")/smoke_lib.sh"
jupyterlab_fast_path
openssh_baked
no_in_image_welcome
grep -m1 -E 'gfx11[0-9]{2}' <<<"$(rocminfo)"
python3 -c 'import torch; print("torch", torch.__version__, "hip", torch.version.hip); assert torch.cuda.is_available() and torch.version.hip'
python3 -c 'import gradio, requests, PIL, numpy; print("gradio", gradio.__version__)'

cd /opt/ComfyUI
(python3 main.py --listen 127.0.0.1 --port 8188 >/tmp/comfyui.log 2>&1 &)
for i in $(seq 1 100); do curl -sf http://127.0.0.1:8188/system_stats >/dev/null && break; sleep 3; done
curl -sf http://127.0.0.1:8188/system_stats >/dev/null || { tail -40 /tmp/comfyui.log; echo "FAIL: ComfyUI did not start on 8188"; exit 1; }
! grep -q "IMPORT FAILED" /tmp/comfyui.log || { grep -A3 "IMPORT FAILED" /tmp/comfyui.log; echo "FAIL: a node failed to import"; exit 1; }
! grep -qE "Enabled pinned memory|Using async weight offloading|DynamicVRAM support detected and enabled" /tmp/comfyui.log || { grep -E "pinned memory|async weight|DynamicVRAM" /tmp/comfyui.log; echo "FAIL: ComfyUI started with pinned memory, async offload or dynamic VRAM"; exit 1; }
echo "ComfyUI on 8188 with the custom nodes loaded and the memory defaults off"

# The workflow's background removal (the RMBG node with BEN2, on ComfyUI's device) on a generated photo of a disc: the
# mask must cover the disc and leave the corners. BEN2 (1.1 GB) is fetched at a fixed commit into $HF_HOME, so only the
# first run downloads it.
BEN2_DIR="${HF_HOME:-$HOME/.cache/huggingface}/local-inpainting/models/RMBG/BEN2"
mkdir -p "$BEN2_DIR" /opt/ComfyUI/models/RMBG
for f in BEN2_Base.pth=926144a876bda06f125555b4f5a239ece89dc6eb838a863700ca9bf192161a1c \
         BEN2.py=16e6132faefc112ea97072b93df40c847a33aad7c04a2e578b417e9ebb6094a7; do
  name=${f%%=*}; sum=${f#*=}
  echo "$sum  $BEN2_DIR/$name" | sha256sum -c --status 2>/dev/null && continue
  timeout 600 curl -fsSL --retry 5 --retry-all-errors --connect-timeout 30 -o "$BEN2_DIR/$name.$$" \
    "${HF_ENDPOINT:-https://huggingface.co}/1038lab/BEN2/resolve/7e1bfdf0b53c9d93d82ed2bccf240ba33b3aed38/$name"
  echo "$sum  $BEN2_DIR/$name.$$" | sha256sum -c --status || { echo "FAIL: $name does not match its sha256"; exit 1; }
  mv "$BEN2_DIR/$name.$$" "$BEN2_DIR/$name"
done
ln -sfn "$BEN2_DIR" /opt/ComfyUI/models/RMBG/BEN2
python3 - <<'EOF'
import json, os, time, urllib.error, urllib.request
import numpy as np
from PIL import Image, ImageDraw
img = Image.new("RGB", (768, 768), (235, 235, 235))
ImageDraw.Draw(img).ellipse((192, 192, 576, 576), fill=(170, 30, 40))
img.save("/opt/ComfyUI/input/rc-smoke-disc.png")
prompt = {"1": {"class_type": "LoadImage", "inputs": {"image": "rc-smoke-disc.png"}},
          "2": {"class_type": "RMBG", "inputs": {"image": ["1", 0], "model": "BEN2", "sensitivity": 1.0, "process_res": 1024,
                                                  "mask_blur": 0, "mask_offset": 0, "invert_output": False,
                                                  "refine_foreground": False, "background": "Alpha",
                                                  "background_color": "#222222"}},
          "3": {"class_type": "SaveImage", "inputs": {"images": ["2", 2], "filename_prefix": "rc-smoke-mask"}}}
req = urllib.request.Request("http://127.0.0.1:8188/prompt", json.dumps({"prompt": prompt}).encode(),
                             {"Content-Type": "application/json"})
try:
    pid = json.load(urllib.request.urlopen(req, timeout=60))["prompt_id"]
except urllib.error.HTTPError as e:
    raise SystemExit(f"FAIL: ComfyUI rejected the prompt: {e.read().decode()[:2000]}")
t0 = time.time()
while True:
    h = json.load(urllib.request.urlopen(f"http://127.0.0.1:8188/history/{pid}", timeout=30)).get(pid)
    if h and (h["status"].get("completed") or h["status"].get("status_str") == "error"):
        break
    if time.time() - t0 > 600:
        raise SystemExit("FAIL: BEN2 did not finish within 600 s")
    time.sleep(2)
if h["status"].get("status_str") != "success":
    raise SystemExit(f"FAIL: BEN2 failed: {json.dumps(h['status'])[:2000]}")
out = h["outputs"]["3"]["images"][0]
mask = np.asarray(Image.open(os.path.join("/opt/ComfyUI/output", out["subfolder"], out["filename"])).convert("L")) / 255
disc = mask[288:480, 288:480].mean()
corners = np.concatenate([mask[:96, :96].ravel(), mask[-96:, -96:].ravel()]).mean()
print(f"BEN2 background removal in {time.time() - t0:.1f} s: mask {disc:.2f} on the disc, {corners:.2f} in the corners")
if not (disc > 0.9 and corners < 0.1):
    raise SystemExit("FAIL: the BEN2 mask does not separate the disc from the background")
EOF
pkill -f "main.py --listen" || true
torch_gemm_floor   # fp32/bf16 matmul speed with the image defaults (TORCH_BLAS_PREFER_HIPBLASLT=0)
echo "SMOKE PASS"
