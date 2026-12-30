#!/bin/bash
# Smoke for xgoduck-supermimic-workshop on ONE W7900D (gfx1100), within the smoke Job's limits (8 CPUs, 48 GiB).
# The workshop runs on one GPU from the notebook in the template's clone of the workshop repository; this checks the
# environment it runs in, with the image's pinned copy of the workshop scripts: the launch fast path, PyTorch and ROCm
# Warp sharing the GPU, MuJoCo's offline renderer, the notebook's smoke training (64 envs x 8 iterations, physics
# sampling -> world model -> SHAC update -> checkpoint and ONNX export), and a closed-loop evaluation of the bundled
# 1200-iteration checkpoint (256 envs x 20 s with the real-robot runtime and hardware randomization). It does not open
# the notebook. Nothing is downloaded; Warp compiles its kernels at first use (a few minutes, cached under /tmp).
set -euo pipefail
. "$(dirname "$0")/smoke_lib.sh"

W=/opt/xgoduck-supermimic-workshop
export WARP_CACHE_PATH=/tmp/warp-cache

# 1. The launch fast path, SSH, and nothing the template supplies baked into the image.
jupyterlab_fast_path
openssh_baked
no_in_image_welcome
if compgen -G "$W/*.ipynb" >/dev/null || [ -n "$(ls -A /workspace 2>/dev/null)" ]; then
    echo "FAIL: the notebook comes from the template's clone; nothing may be baked into the image or /workspace"; exit 1
fi
echo "workshop scripts: ${W} at $(cat "$W/.source-commit")"

# 2. The GPU: exactly one gfx1100.
echo "== rocminfo"; grep -m1 -E 'gfx1100' <<<"$(rocminfo)"

# 3. PyTorch and Warp on the same GPU: a Warp kernel on the GPU and on the CPU (warp-clang), and a kernel writing into
#    a torch tensor through wp.from_torch (zero copy, so both must use the same HIP runtime). Warp reads a kernel's
#    source from its file, so the check is written to one.
echo "== torch + warp"
cat > /tmp/smoke_warp.py <<'PY'
import numpy as np
import torch
import warp as wp
assert torch.version.hip and torch.cuda.device_count() == 1, "expected exactly one visible GPU"
arch = torch.cuda.get_device_properties(0).gcnArchName
assert arch.startswith("gfx1100"), f"expected gfx1100, got {arch!r}"
wp.init()
assert wp.__version__ == "1.13.0+rocm.0", wp.__version__
assert wp.get_cuda_device_count() == 1 and wp.is_cpu_available(), "Warp needs one GPU and its CPU backend"

@wp.kernel
def saxpy(a: float, x: wp.array(dtype=float), y: wp.array(dtype=float)):
    i = wp.tid()
    y[i] = a * x[i] + y[i]

for dev in ("cpu", "cuda:0"):
    x = wp.full(4096, 2.0, dtype=float, device=dev)
    y = wp.ones(4096, dtype=float, device=dev)
    wp.launch(saxpy, dim=4096, inputs=[3.0, x, y], device=dev)
    assert np.allclose(y.numpy(), 7.0), dev
t = torch.ones(4096, device="cuda")
wp.launch(saxpy, dim=4096, inputs=[2.0, wp.from_torch(torch.ones(4096, device="cuda")), wp.from_torch(t)], device="cuda:0")
wp.synchronize()
assert torch.allclose(t, torch.full_like(t, 3.0)), "torch tensor not updated through wp.from_torch"
print("torch", torch.__version__, "| warp", wp.__version__, "|", arch, "| GPU, CPU and torch interop kernels OK")
PY
python3 /tmp/smoke_warp.py

# 4. MuJoCo's offline renderer (OSMesa) draws the XgoDuck render scene.
echo "== mujoco osmesa"
python3 - <<'PY'
import os
import mujoco
assert os.environ.get("MUJOCO_GL") == "osmesa", os.environ.get("MUJOCO_GL")
m = mujoco.MjModel.from_xml_path("/opt/xgoduck-supermimic-workshop/assets/render_model/scene_render.xml")
d = mujoco.MjData(m)
mujoco.mj_forward(m, d)
r = mujoco.Renderer(m, 240, 320)
r.update_scene(d)
img = r.render()
r.close()
assert img.shape == (240, 320, 3) and img.std() > 5, f"blank frame (std {img.std():.1f})"
print(f"mujoco {mujoco.__version__}: rendered {img.shape} with OSMesa, {m.nbody} bodies")
PY

# 5. The notebook's smoke training cell, then the checks its ONNX cell makes on the exported policy.
echo "== supermimic smoke training"
cd "$W"
timeout 1500 python3 scripts/run_workshop_train.py --gpu 0 --raw -- \
    --clips motions/clips.txt --num-envs 64 --iterations 8 --collect-steps 4 \
    --wm-only-iters 5 --wm-batch 64 --wm-batches 2 --pi-batch 64 \
    --log-every 1 --save-every 8 --run-dir /tmp/smoke_64x8 > /tmp/smoke_train.log 2>&1 \
    || { tail -40 /tmp/smoke_64x8/train.log /tmp/smoke_train.log; exit 1; }
grep -E 'SuperMimicWalk it|SUPERMIMIC_WALK_FINISHED' /tmp/smoke_train.log
grep -q 'SUPERMIMIC_WALK_FINISHED reason=max_iterations it=8' /tmp/smoke_train.log
python3 - <<'PY'
import sys
import numpy as np
import onnxruntime as ort
import torch
sys.path.insert(0, "/opt/xgoduck-supermimic-workshop/scripts")
from supermimic_walk_lib import GOAL_FLAT_DIM, OBS_HIST_DIM, SuperMimicExport, SuperMimicPolicy
ck = torch.load("/tmp/smoke_64x8/checkpoints/model_0008.pt", map_location="cpu", weights_only=False)
pol = SuperMimicPolicy()
pol.load_state_dict(ck["pol"])
export = SuperMimicExport(pol).cpu().eval()
sess = ort.InferenceSession("/tmp/smoke_64x8/xgoduck_walk_supermimic_latest.onnx", providers=["CPUExecutionProvider"])
obs = np.random.randn(8, OBS_HIST_DIM).astype(np.float32)
goal = np.random.randn(8, GOAL_FLAT_DIM).astype(np.float32)
with torch.no_grad():
    ref = export(torch.from_numpy(obs), torch.from_numpy(goal)).numpy()
diff = float(np.abs(ref - sess.run(["actions"], {"obs_hist": obs, "goal": goal})[0]).max())
assert diff < 1e-5, f"ONNX differs from PyTorch by {diff}"
print(f"ONNX export matches PyTorch (max abs diff {diff:.1e})")
PY

# 6. Closed-loop evaluation of the bundled checkpoint (trained on a W7900D: 252/256 envs survive, MPJPE 1.74 deg).
#    The evaluation is seeded; the floors leave room for the numerical differences of another software stack.
echo "== closed-loop evaluation (256 envs x 20 s)"
timeout 1500 python3 - <<'PY'
import json, subprocess, sys
sys.path.insert(0, "/opt/xgoduck-supermimic-workshop/scripts")
from run_workshop_train import build_rocm_env
W = "/opt/xgoduck-supermimic-workshop"
r = subprocess.run([sys.executable, f"{W}/scripts/eval_supermimic_walk.py", f"{W}/runs/train_1g8c_8192_1200/checkpoints/model_1200.pt",
                    "--clips", f"{W}/motions/clips.txt", "--per-group", "32", "--runtime", "--hw-dr", "--out", "/tmp/eval.json"],
                   env=build_rocm_env("0"), capture_output=True, text=True)
if r.returncode:
    print(r.stdout[-3000:], r.stderr[-3000:]); sys.exit(f"evaluation failed ({r.returncode})")
ev = json.load(open("/tmp/eval.json"))
falls = sum(g["falls"] for g in ev["groups"].values())
envs = sum(g["envs"] for g in ev["groups"].values())
print(f"survival {envs - falls}/{envs}, MPJPE {ev['overall_mpjpe_deg']:.2f} deg,",
      {k: g["falls"] for k, g in ev["groups"].items()})
assert envs == 256 and envs - falls >= 236, "closed-loop survival below 236/256"
assert ev["overall_mpjpe_deg"] < 2.5, "imitation error above 2.5 deg"
PY

# 7. The notebook server starts and answers.
echo "== notebook"
cd /tmp
(jupyter lab --no-browser --ip=127.0.0.1 --port=18888 --ServerApp.token=smoke --allow-root >/tmp/jl.log 2>&1 &)
for i in $(seq 1 60); do curl -sf "http://127.0.0.1:18888/api/status?token=smoke" >/dev/null && { echo "jupyter ok"; break; }; sleep 2; done
curl -sf "http://127.0.0.1:18888/api/status?token=smoke" >/dev/null || { tail -20 /tmp/jl.log; exit 1; }

torch_gemm_floor   # fp32/bf16 matmul speed with the image defaults (TORCH_BLAS_PREFER_HIPBLASLT=0)
echo "SMOKE PASS"
