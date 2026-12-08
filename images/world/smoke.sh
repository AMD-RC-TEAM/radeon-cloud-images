#!/bin/bash
# Smoke for world on one W7900D. The world itself needs 5 cards and the 27.8 GB weights from the model store, so this
# checks what the image brings, as its non-root user:
#  1. GPU visible to torch, the ROCm of the base matches the runtime's torch (HIP version as in wm4's image), GEMM speed.
#  2. The app's imports, antlr4 from the pinned wheel (unpacked by the build, not from the runtime input), the checkpoint link, torch.load's
#     weights_only default, TORCH_FORCE_WEIGHTS_ONLY_LOAD refusing an explicit weights_only=False (SGLang has some),
#     and no explicit non-weights_only load in ABot-World or the app.
#  3. hk's pinned decisions in the image, and nothing that downloads: HF_HUB_OFFLINE, no fetch in start.sh, no
#     download or HF_ENDPOINT in the app.
set -euo pipefail
. "$(dirname "$0")/smoke_lib.sh"
grep -m1 -E 'gfx1[12][0-9]{2}' <<<"$(rocminfo)"
[ "$(id -u)" = 10001 ] || { echo "FAIL: the image runs as $(id -u), not 10001"; exit 1; }
# The smoke Job sets HF_ENDPOINT for every image (tools/release.py), so the environment can't show the image's own;
# what keeps the hub offline is the image's HF_HUB_OFFLINE, which the Job doesn't set.
[ "${HF_HUB_OFFLINE:-}" = 1 ] || { echo "FAIL: HF_HUB_OFFLINE is not 1 (Dockerfile, ENV)"; exit 1; }
unset HF_ENDPOINT
case ":$PATH:" in *:/opt/venv/bin:*) echo "FAIL: the image's PATH has /opt/venv/bin (Dockerfile, ENV PATH)"; exit 1 ;; esac
test -s /usr/share/world/world-runtime.members && test -s /usr/share/world/world-hk-pin.members
export PATH=/opt/venv/bin:$PATH   # as start.sh

/opt/venv/bin/python - <<'PY'
import importlib.metadata as md, os, torch
assert torch.cuda.is_available(), "FAIL: no GPU"
# as in wm4's sglang-radeon-abot@6adb0654 (images/world/README.md); a different base ROCm breaks the runtime's torch
assert torch.version.hip == "7.2.53211-e1a6bc5663", torch.version.hip
assert torch.__version__ == "2.9.1+rocm7.2.1.gitff65f5bc", torch.__version__
print("torch", torch.__version__, "hip", torch.version.hip)
import antlr4, fastapi, uvicorn, imageio, PIL, sglang, abot_world  # noqa: F401
dist = md.distribution("antlr4-python3-runtime")
assert dist.version == "4.9.3" and str(dist.locate_file("")).startswith("/opt/venv/"), dist.locate_file("")
assert dist.read_text("RECORD") and (dist.read_text("INSTALLER") or "").strip() == "zipfile", "FAIL: antlr4 not from the wheel"
assert os.readlink("/opt/abot-world/checkpoints/ABot-World-0-5-5B-Iris") == "/models/ABot-World-0-5-5B-Iris"
print("imports, antlr4 wheel, checkpoint link: ok")
# ABot-World loads Wan2.2_VAE.pth with torch.load's default (vae2_2.py); the default has to stay weights_only
import io, pickle
assert not os.environ.get("TORCH_FORCE_NO_WEIGHTS_ONLY_LOAD"), "FAIL: TORCH_FORCE_NO_WEIGHTS_ONLY_LOAD is set"
buf = io.BytesIO()
torch.save({"f": print}, buf)
buf.seek(0)
try:
    torch.load(buf, map_location="cpu")
except pickle.UnpicklingError:
    print("torch.load defaults to weights_only: ok")
else:
    raise SystemExit("FAIL: torch.load loads any pickle by default")
assert os.environ.get("TORCH_FORCE_WEIGHTS_ONLY_LOAD") == "1", "FAIL: TORCH_FORCE_WEIGHTS_ONLY_LOAD is not 1 (Dockerfile, ENV)"
buf.seek(0)
try:
    torch.load(buf, map_location="cpu", weights_only=False)
except pickle.UnpicklingError:
    print("torch.load(weights_only=False) is weights_only too: ok")
else:
    raise SystemExit("FAIL: torch.load(weights_only=False) loads any pickle")
PY

test -d /opt/world-hk/autotune && ! ls -d /opt/world-hk/rank* 2>/dev/null
cp -r /opt/world-hk/. "$(mktemp -d)"/ || { echo "FAIL: uid 10001 can't copy hk's decisions"; exit 1; }
test -x /opt/world-app/start.sh
! grep -nE 'hf_hub_download|snapshot_download|/seed|wm6\.pin|HF_ENDPOINT' /opt/world-app/start.sh \
  || { echo "FAIL: start.sh downloads or times"; exit 1; }
! grep -rnE --include='*.py' 'hf_hub_download|snapshot_download|HF_ENDPOINT' /opt/world-app \
  || { echo "FAIL: the app downloads"; exit 1; }
echo "hk decisions in the image, start.sh without fetch: ok"
# no load path that takes a pickle as code (torch or numpy); SGLang's pickle.load(s) on its own IPC isn't a file load
! grep -rnE --include='*.py' 'weights_only *= *False|pickle\.load\(|pickle_module *=|allow_pickle *= *True' \
    /opt/abot-world /opt/world-app \
  || { echo "FAIL: a non-weights_only load in ABot-World or the app"; exit 1; }
! grep -rnE --include='*.py' 'pickle_module *=|allow_pickle *= *True' /opt/sglang-src \
  || { echo "FAIL: a non-weights_only load in SGLang"; exit 1; }
# SGLang's own weights_only=False (legacy .bin loader, RIFE, debug tools, tests) are listed, and refused as checked above
echo "SGLang weights_only=False, weights_only under TORCH_FORCE_WEIGHTS_ONLY_LOAD:"
grep -rnE --include='*.py' 'weights_only *= *False' /opt/sglang-src || true
echo "every torch.load weights_only: ok"
torch_gemm_floor   # fp32/bf16 matmul speed with TORCH_BLAS_PREFER_HIPBLASLT=0
echo "SMOKE PASS"
