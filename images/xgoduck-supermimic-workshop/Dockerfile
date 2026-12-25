# XgoDuck SuperMimic workshop (https://github.com/charyang-ai/xgoduck-supermimic-amd-workshop) on one Radeon PRO W7900D
# (gfx1100): from-scratch training of an omnidirectional walking policy for the 14-DoF XgoDuck biped with SuperMimic
# (learned differentiable world model + short-horizon analytic policy gradients) in MuJoCo Warp, closed-loop
# evaluation, offline video rendering (OSMesa) and an ONNX export check, all on a single GPU.
# The environment of the workshop's scripts/setup_rocm_env.sh, rebuilt from pinned sources on the same kind of base
# (ROCm 7.2, PyTorch 2.10): ROCm Warp 1.13.0 built from source for gfx1100, MuJoCo 3.10.0, MuJoCo Warp 3.8.1 with the
# workshop's ROCm patch, mjlab 1.3.0, and the XgoDuck task and BAM actuator packages from the workshop repository.
# The workshop itself (the notebook, its scripts and reference gaits) is not used from the image: the Radeon Cloud
# template clones the workshop repository into /workspace, so it changes without an image rebuild. The copy of the
# repository in /opt/xgoduck-supermimic-workshop (pinned commit, notebook removed) provides the two packages above and
# the scripts the smoke runs. No model or dataset is needed: the policy is trained from random weights.
FROM docker.io/rocm/pytorch:rocm7.2.4_ubuntu24.04_py3.12_pytorch_release_2.10.0@sha256:4449f856653602317e4101a76fce599c7fcd58ccec2e539951fce5f73083179e

# The build sets this to a PyPI mirror reachable from the build cluster; it is not kept in the image.
ARG PIP_INDEX_URL
ARG APT_MIRROR=mirrors.aliyun.com

# 1. MuJoCo's offline renderer (OSMesa) and its GL/GLFW libraries, ffmpeg for the replay video (the packages
#    scripts/setup_rocm_env.sh installs; the base already has git, curl, gcc/g++ 13 and the ROCm toolchain), and 7zip
#    to unpack the LLVM libraries Warp's CPU backend links (step 2).
COPY add_packages.sh /tmp/add_packages.sh
RUN sh /tmp/add_packages.sh ffmpeg libosmesa6 libgl1 libgl1-mesa-dri libglfw3 libxcursor1 libxi6 libxinerama1 7zip \
 && rm -f /tmp/add_packages.sh

# 2. ROCm Warp 1.13.0 (ROCm/warp release/1.13.0.amd0, the version the workshop is validated with; prebuilt ROCm Warp
#    wheels start at 1.14 and need the ROCm 10.2 runtime) built for gfx1100 only, the way ROCm/warp's own
#    docker/rocm/Dockerfile builds it: "-Xarch_device -fno-inline" keeps the device compile of warp.cu to minutes
#    (without it, about two hours). Kernels written in Python, which include all of MuJoCo Warp's physics, are compiled
#    at run time by HIPRTC for the GPU present and are not affected.
#    warp-clang (Warp's CPU kernels) links the prebuilt LLVM 18.1.3 libraries that build_lib.py would fetch with
#    NVIDIA's packman; they are downloaded here instead, checked by sha256, and passed with --llvm-path.
#    Installed as a regular wheel (its setup.py packs warp/bin), then the source tree is removed.
ARG WARP_COMMIT=5035c8edfa2fcc7b452978493fc3c9d1d31a5fa5
ARG WARP_HIP_ARCH=gfx1100
ARG LLVM_PKG=clang%2Bllvm-warp@18.1.3-linux-x86_64-gcc9.4.7z
COPY fetch.py /tmp/rc/
RUN python3 /tmp/rc/fetch.py src ROCm/warp ${WARP_COMMIT} /tmp/rc/warp \
 && python3 /tmp/rc/fetch.py file 243464cc1492e5fb2c7fdd6f45e5cf6b57942f9985e449a5598dcdb666ecfb40 /tmp/rc/llvm.7z \
      "https://d4i3qtqj3r0z5.cloudfront.net/${LLVM_PKG}" \
 && mkdir /tmp/rc/llvm && cd /tmp/rc/llvm && "$(command -v 7z || command -v 7zz)" x -y /tmp/rc/llvm.7z >/dev/null \
 && test -d /tmp/rc/llvm/lib && test -d /tmp/rc/llvm/include \
 && cd /tmp/rc/warp \
 && python3 build_lib.py --rocm-path=/opt/rocm --hip-arch=${WARP_HIP_ARCH} --hipcc-options="-Xarch_device -fno-inline" \
      --llvm-path=/tmp/rc/llvm \
 && python3 -m pip install --no-cache-dir --no-deps --no-build-isolation /tmp/rc/warp \
 && cd / && rm -rf /tmp/rc/warp /tmp/rc/llvm /tmp/rc/llvm.7z /root/.cache \
 && python3 -c 'import os, warp; d = os.path.join(os.path.dirname(warp.__file__), "bin"); \
assert warp.__version__ == "1.13.0+rocm.0", warp.__version__; \
assert all(os.path.isfile(os.path.join(d, f)) for f in ("warp.so", "warp-clang.so")), os.listdir(d); print("warp", warp.__version__)'

# 3. Every Python package at the version resolved for this base (requirements.txt, --no-deps): the workshop's
#    validated versions, except where the base's pillow 12.2.0 and typing_extensions 4.15.0 need an older release
#    (mjviser 0.0.14, pydantic 2.13.5, pydantic_core 2.46.5, anyio 4.14.2). Every package of the base is a constraint,
#    so the build fails instead of replacing one: Kaniko's --use-new-run does not keep a deleted base file deleted, so
#    a replaced base package would leave two versions in the image. warp-lang is not in the file (step 2).
COPY requirements.txt /tmp/rc/
RUN python3 -m pip freeze --all | grep -E '^[A-Za-z0-9_.-]+==' > /tmp/rc/base-constraints.txt \
 && python3 -m pip install --no-cache-dir --no-deps -c /tmp/rc/base-constraints.txt -r /tmp/rc/requirements.txt \
 && rm -rf /tmp/rc/requirements.txt /tmp/rc/base-constraints.txt /root/.cache

# 4. The workshop repository at a pinned commit: the XgoDuck task package (mjlab_microduck) and the BAM actuator model
#    are installed from it in editable mode, as scripts/setup_rocm_env.sh does, and its ROCm patch for MuJoCo Warp
#    (scripts/patch_mjwarp_rocm.py: skip texture uploads for raycast-only sensor contexts) is applied. The notebook,
#    the replay video and the recorded rollout are removed; the scripts, reference gaits, render model and the bundled
#    1200-iteration checkpoint stay for the smoke. Each kept tree records its commit in .source-commit.
ARG WORKSHOP_COMMIT=917c13a5783322983ee1cb8d5e935ddbca3eeb05
RUN W=/opt/xgoduck-supermimic-workshop \
 && python3 /tmp/rc/fetch.py src charyang-ai/xgoduck-supermimic-amd-workshop ${WORKSHOP_COMMIT} $W \
 && rm -f $W/*.ipynb $W/Dockerfile $W/assets/gait_overview_banner.png $W/runs/*/replay_*.mp4 $W/runs/*/rollout_*.npz \
 && echo "${WORKSHOP_COMMIT}" > $W/.source-commit \
 && python3 -m pip install --no-cache-dir --no-deps --no-build-isolation -e $W/vendor/xgoduck_rl/vendor/bam \
 && python3 -m pip install --no-cache-dir --no-deps -e $W/vendor/xgoduck_rl \
 && python3 $W/scripts/patch_mjwarp_rocm.py \
 && grep -q 'range(mjm.ntex if use_textures else 0)' "$(python3 -c 'import mujoco_warp, os; print(os.path.dirname(mujoco_warp.__file__))')/_src/io.py" \
 && rm -rf /tmp/rc /root/.cache

# The workshop's run-time settings: MuJoCo renders offline with OSMesa, and its scripts keep HIP graphs off
# (scripts/run_workshop_train.py sets both for its own subprocesses as well).
ENV MUJOCO_GL=osmesa \
    XGO_HIP_GRAPHS=0

# SSH sessions keep only the image's toolchain variables (tools/keep_image_env.sh), so set these two there as well:
# login shells read /etc/profile.d, and `ssh host cmd` the first line of /etc/bash.bashrc.
RUN printf '[ -n "${MUJOCO_GL+x}" ] || export MUJOCO_GL=%s\n[ -n "${XGO_HIP_GRAPHS+x}" ] || export XGO_HIP_GRAPHS=%s\n' \
      "$MUJOCO_GL" "$XGO_HIP_GRAPHS" > /etc/profile.d/zz-xgoduck-supermimic-env.sh \
 && { echo '[ -r /etc/profile.d/zz-xgoduck-supermimic-env.sh ] && . /etc/profile.d/zz-xgoduck-supermimic-env.sh  # xgoduck-supermimic'; \
      cat /etc/bash.bashrc; } > /tmp/bash.bashrc \
 && cat /tmp/bash.bashrc > /etc/bash.bashrc && rm -f /tmp/bash.bashrc

# OpenSSH server baked in, so Radeon Cloud's SSH setup finds sshd and skips its launch-time apt install
# (which depends on the Ubuntu archive being fast from the cluster). Host keys are generated per instance.
COPY add_openssh.sh /tmp/add_openssh.sh
RUN sh /tmp/add_openssh.sh && rm -f /tmp/add_openssh.sh

# Radeon Cloud's launch step pip-installs JupyterLab into any image that lacks a compatible one (18-188 s per launch).
# Bake it in, pinned, without changing anything already installed (add_jupyterlab.sh; the smoke verifies both).
# ipykernel and ipywidgets (the workshop's quiz) are in requirements.txt.
COPY add_jupyterlab.sh /tmp/add_jupyterlab.sh
RUN sh /tmp/add_jupyterlab.sh && rm -f /tmp/add_jupyterlab.sh

# JupyterLab terminals start "$SHELL -l" and fall back to sh when SHELL is unset (no history, no tab completion).
ENV SHELL=/bin/bash

# Use rocBLAS, not hipBLASLt, for torch matmuls on the W7900D (gfx1100); see images/comfyui/Dockerfile.
# smoke_lib.sh torch_gemm_floor checks it.
ENV TORCH_BLAS_PREFER_HIPBLASLT=0

RUN python3 -c 'import importlib.metadata as m; \
import torch, warp, mujoco, mujoco_warp, mjlab, mjlab_microduck, bam, onnx, onnxruntime, ipywidgets; \
assert torch.version.hip and torch.__version__.startswith("2.10.0"), torch.__version__; \
v = {p: m.version(p) for p in ("warp-lang", "mujoco", "mujoco-warp", "mjlab", "mjlab-microduck", "better-actuator-models")}; \
assert v == {"warp-lang": "1.13.0+rocm.0", "mujoco": "3.10.0", "mujoco-warp": "3.8.1", "mjlab": "1.3.0", \
"mjlab-microduck": "0.1.0", "better-actuator-models": "1.0.1"}, v; print(v)'
