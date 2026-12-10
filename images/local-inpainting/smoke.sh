#!/bin/bash
# Smoke for the local inpainting workshop image on one W7900D: what the workshop notebook relies on, and two real edits.
#  1. JupyterLab fast path, sshd, gfx1100 visible to torch, ComfyUI v0.29.0 and the workshop's app.py import.
#  2. ComfyUI's memory defaults (rc_memory_defaults.py) hold for `python3 main.py`, the way the notebook starts it.
#  3. prepare_models.sh downloads the ~32 GB of models unless they are already there (there is no mount in CI), checks
#     them against the workshop's models.sha256 and links them into /opt/ComfyUI/models.
#  4. ComfyUI starts with the seven custom nodes loaded and every node type of workflow.json registered.
#  5. The notebook's first two examples run through the workshop's own API helpers (app.py): object removal without a
#     reference image, and a clothes swap whose reference goes through BEN2 on the GPU. Both must change the masked
#     area; for the removal, every pixel outside the crop around the mask must be unchanged.
#  6. one_click_start.sh --webui-only starts the Gradio WebUI against the running ComfyUI, and it answers on 7860.
set -euo pipefail
. "$(dirname "$0")/smoke_lib.sh"
jupyterlab_fast_path
openssh_baked
no_in_image_welcome
grep -m1 -E 'gfx11[0-9]{2}' <<<"$(rocminfo)"
python3 -c 'import torch; print("torch", torch.__version__, "hip", torch.version.hip); assert torch.cuda.is_available() and torch.version.hip'
python3 -c 'import sys; sys.path.insert(0, "/opt/ComfyUI"); import comfyui_version as v; print("ComfyUI", v.__version__); assert v.__version__ == "0.29.0"'
(cd /opt/local-inpainting && python3 -c 'import app; print("workshop app.py imports; workflow", app.WORKFLOW_PATH)')

# Memory defaults (rc_memory_defaults.py): off for any start path, ComfyUI's own defaults back with the opt-out.
mem_args() { (cd /opt/ComfyUI && env "$@" python3 -c 'import sys, comfy.options; comfy.options.enable_args_parsing(); sys.argv = ["main.py"]
from comfy.cli_args import args; print(args.disable_pinned_memory, args.disable_async_offload, args.disable_dynamic_vram)'); }
test "$(mem_args)" = "True True True" || { echo "FAIL: pinned memory / async offload / dynamic VRAM not off by default"; exit 1; }
test "$(mem_args RC_COMFYUI_UPSTREAM_MEMORY=1)" = "False False False" || { echo "FAIL: RC_COMFYUI_UPSTREAM_MEMORY=1 did not restore the defaults"; exit 1; }
echo "memory defaults: pinned host memory, async offload and dynamic VRAM off; RC_COMFYUI_UPSTREAM_MEMORY=1 restores them"

# The models are not baked in. In CI they go to the node's persistent HF cache (/hf-cache), so only the first smoke
# downloads them; prepare_models.sh fetches what is missing (hf-mirror and ModelScope), checks every file's sha256 and
# links the files into /opt/ComfyUI/models.
export MODELS_DIR=${HF_HOME:-/tmp}/local-inpainting/models
mkdir -p "$MODELS_DIR"
t0=$(date +%s)
bash /opt/local-inpainting/scripts/prepare_models.sh --download --verify
echo "models: ready in $MODELS_DIR ($(du -sh "$MODELS_DIR" | cut -f1), $(( $(date +%s) - t0 )) s)"

cd /opt/ComfyUI
(python3 main.py --listen 127.0.0.1 --port 8188 >/tmp/comfyui.log 2>&1 &)
for i in $(seq 1 120); do curl -sf http://127.0.0.1:8188/system_stats >/dev/null && break; sleep 3; done
curl -sf http://127.0.0.1:8188/system_stats >/dev/null || { tail -40 /tmp/comfyui.log; echo "FAIL: ComfyUI did not start on 8188"; exit 1; }
! grep -q "IMPORT FAILED" /tmp/comfyui.log || { grep -A3 "IMPORT FAILED" /tmp/comfyui.log; echo "FAIL: a node failed to import"; exit 1; }
! grep -qE "Enabled pinned memory|Using async weight offloading|DynamicVRAM support detected and enabled" /tmp/comfyui.log || { grep -E "pinned memory|async weight|DynamicVRAM" /tmp/comfyui.log; echo "FAIL: ComfyUI started with pinned memory, async offload or dynamic VRAM"; exit 1; }
python3 - <<'PY'
import json, urllib.request
types = sorted({n["class_type"] for n in json.load(open("/opt/local-inpainting/workflow.json")).values()})
info = json.load(urllib.request.urlopen("http://127.0.0.1:8188/object_info", timeout=120))
missing = [t for t in types if t not in info]
assert not missing, f"FAIL: workflow node types not registered: {missing}"
print(f"ComfyUI on 8188: all {len(types)} node types of workflow.json registered")
PY

python3 - <<'PY'
import sys, time, uuid
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw
sys.path.insert(0, "/opt/local-inpainting")
import app

images, upload = Path("/opt/local-inpainting/image"), Path("/tmp/rc-smoke-upload")
upload.mkdir(exist_ok=True)


def inpaint(name, box, prompt, reference=None):
    """The notebook's inpaint() helper: the mask goes in the alpha channel, the edit runs through workflow.json."""
    image = np.array(Image.open(images / name).convert("RGB"))
    mask = Image.new("L", (image.shape[1], image.shape[0]), 0)
    ImageDraw.Draw(mask).rectangle(box, fill=255)
    mask = np.array(mask)
    ref, has_ref = app.prepare_reference_image(str(images / reference) if reference else None)
    tag = uuid.uuid4().hex[:8]
    main_file, ref_file = upload / f"smoke_main_{tag}.png", upload / f"smoke_ref_{tag}.png"
    Image.fromarray(app.create_rgba_with_mask(image, mask)).save(main_file)
    Image.fromarray(ref).save(ref_file)
    app.upload_image_to_comfyui(str(main_file))
    app.upload_image_to_comfyui(str(ref_file))
    wf = app.load_workflow()
    wf["322"]["inputs"]["image"] = main_file.name
    wf["325"]["inputs"]["image"] = ref_file.name
    wf["223"]["inputs"]["value"] = prompt
    wf["196"]["inputs"]["to_ref"] = has_ref
    wf["172"]["inputs"].update(seed=42, steps=4, cfg=1.0, denoise=1.0)
    t0 = time.time()
    entry = app.wait_for_completion(app.queue_prompt(wf), timeout=1200)
    result = np.array(app.download_output_images(entry)[0].convert("RGB"))
    # The workflow resizes the input to a multiple of 32 (nearest); compare on the result's grid.
    h, w = result.shape[:2]
    src = np.array(Image.fromarray(image).resize((w, h), Image.NEAREST)).astype(int)
    inside = np.array(Image.fromarray(mask).resize((w, h), Image.NEAREST)) > 127
    return np.abs(src - result.astype(int)).max(axis=2), inside, time.time() - t0


# 1. Object removal (notebook example 1): the edit stays inside the crop that CropByMask takes around the mask
#    (its bounding box, 35 px of growth and 10 px of blur, 256 px of context, rounded to 8; measured 292-294 px from
#    the mask on 12-09); everything else is the input.
diff, inside, secs = inpaint("4.png", (1590, 640, 1880, 850), "Remove the receipt on the table and keep the table clean.")
ys, xs = np.where(inside)
margin = 35 + 256 + 32
outside = np.ones_like(inside)
outside[max(0, ys.min() - margin):ys.max() + margin, max(0, xs.min() - margin):xs.max() + margin] = False
change = diff[inside].mean()
assert change > 15, f"FAIL: object removal left the masked area almost unchanged (mean {change:.1f}/255)"
assert not diff[outside].any(), f"FAIL: object removal changed {int((diff[outside] > 0).sum())} pixels outside the crop"
print(f"object removal: {diff.shape[1]}x{diff.shape[0]} in {secs:.0f} s (includes loading the models), mean change "
      f"{change:.0f}/255 in the mask, {(diff == 0).mean():.0%} of all pixels unchanged, none outside the crop")

# 2. Clothes swap (notebook example 2): the reference image goes through BEN2 (on the GPU) into the edit.
diff, inside, secs = inpaint("2-clothes.png", (120, 940, 860, 1530),
                             "Replace the person's clothes with the clothes in the reference image.",
                             reference="2-clothes-Reference.png")
change = diff[inside].mean()
assert change > 15, f"FAIL: clothes swap left the masked area almost unchanged (mean {change:.1f}/255)"
print(f"clothes swap with BEN2: {diff.shape[1]}x{diff.shape[0]} in {secs:.0f} s, mean change {change:.0f}/255 in the mask")
PY

cd /opt/local-inpainting
./one_click_start.sh --webui-only --no-tunnel
curl -sf http://127.0.0.1:7860/ >/dev/null || { tail -40 .runtime/logs/app.log; echo "FAIL: the WebUI did not answer on 7860"; exit 1; }
echo "WebUI: one_click_start.sh --webui-only serves Gradio on 7860"
./stop.sh >/dev/null 2>&1 || true
pkill -f "main.py --listen" || true
torch_gemm_floor   # fp32/bf16 matmul speed with the image defaults (TORCH_BLAS_PREFER_HIPBLASLT=0)
echo "SMOKE PASS"
