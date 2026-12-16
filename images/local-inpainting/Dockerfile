# Local inpainting workshop (https://github.com/Kaihui-AMD/local-inpainting-workshop) on Radeon PRO W7900 / W7900D
# (gfx1100): Qwen-Image-Edit-2511 FP8 with the Lightning 4-step LoRA in ComfyUI v0.29.0, the workflow's seven custom
# nodes (BEN2 background removal runs on the GPU), and the Python packages of the workshop's Gradio WebUI.
# The workshop itself (the notebook, app.py, workflow.json and the scripts) is not in the image: the Radeon Cloud template
# clones the workshop repository into /workspace/local-inpainting-workshop, so it changes without an image rebuild.
# The ~32 GB of models are not in the image either: a read-only mount at /models/local-inpainting is used when the
# platform provides one (events); otherwise the notebook's prepare_models.sh downloads them into /workspace/models once.
#
# No RUN step executes code from the fetched ComfyUI or node trees: they are unpacked as data (fetch_src.py, pinned
# commits), and the only build-time change to them is this directory's rc_memory_defaults.py patching ComfyUI's
# comfy/cli_args.py.
FROM docker.io/rocm/pytorch:rocm7.2.1_ubuntu24.04_py3.12_pytorch_release_2.9.1@sha256:96a2fb24dec9896e2f8238178f0c49d0dcc4c7dcc597be09e4564316bd86d191

# The build sets this to a PyPI mirror reachable from the build cluster; it is not kept in the image.
ARG PIP_INDEX_URL
ARG APT_MIRROR=mirrors.aliyun.com
# app.py, the notebook and the workshop scripts look for ComfyUI here (and fall back to it when COMFYUI_DIR is unset).
ENV COMFYUI_DIR=/opt/ComfyUI GRADIO_ANALYTICS_ENABLED=False

# aria2 lets prepare_models.sh fetch each model file over 16 connections (it falls back to wget, which the base has).
# The base already has git, curl, wget, libgl1 and libglib2.0 for the OpenCV-based nodes.
COPY add_packages.sh /tmp/add_packages.sh
RUN sh /tmp/add_packages.sh aria2 && rm -f /tmp/add_packages.sh

# ComfyUI v0.29.0, the version the workflow was validated with, and its seven custom nodes at the commits the workshop
# pins (scripts/fetch_sources.sh in the workshop repository). Each node directory keeps its commit in .source-commit,
# which the notebook prints when there is no .git. ComfyUI memory defaults shared with images/comfyui
# (rc_memory_defaults.py says why), set in its argument parser so they hold for every start path.
ARG COMFYUI_COMMIT=a8c44f9b2a0678ac4082e3529a3f43db7472acfe
ARG EDITUTILS_COMMIT=fd87e4c5fdb36032ff129c9d78ee5c1cd6ff30d9
ARG QWENEDITUTILS_COMMIT=cdd4d028c6491d27a40092d7795158668cec9189
ARG LAYERSTYLE_COMMIT=51977b27869af9369e3d11a75d6fe8eb706f9821
ARG MTB_COMMIT=b35b5d8a17c0d59e80a8b3627b679c2c1003d04f
ARG TTP_COMMIT=c8889e40e90e293226cc6810c7d27b9c17300da6
ARG KJNODES_COMMIT=ab72eda7ffad6280422d71ab7d54d3fb87c0ba18
ARG RMBG_COMMIT=a66a5e641a54988d80ed6aad18946081c85f309e
COPY fetch_src.py rc_memory_defaults.py /tmp/rc/
RUN python3 /tmp/rc/fetch_src.py tar Comfy-Org/ComfyUI ${COMFYUI_COMMIT} /opt/ComfyUI \
 && python3 /tmp/rc/rc_memory_defaults.py /opt/ComfyUI/comfy/cli_args.py \
 && for node in \
      "ComfyUI-EditUtils lrzjason/ComfyUI-EditUtils ${EDITUTILS_COMMIT}" \
      "Comfyui-QwenEditUtils lrzjason/Comfyui-QwenEditUtils ${QWENEDITUTILS_COMMIT}" \
      "ComfyUI_LayerStyle chflame163/ComfyUI_LayerStyle ${LAYERSTYLE_COMMIT}" \
      "comfy_mtb melMass/comfy_mtb ${MTB_COMMIT}" \
      "Comfyui_TTP_Toolset TTPlanetPig/Comfyui_TTP_Toolset ${TTP_COMMIT}" \
      "ComfyUI-KJNodes kijai/ComfyUI-KJNodes ${KJNODES_COMMIT}" \
      "ComfyUI-RMBG 1038lab/ComfyUI-RMBG ${RMBG_COMMIT}"; do \
      set -- $node; \
      python3 /tmp/rc/fetch_src.py tar "$2" "$3" "/opt/ComfyUI/custom_nodes/$1" || exit 1; \
      echo "$3" > "/opt/ComfyUI/custom_nodes/$1/.source-commit"; \
    done \
 && echo "${COMFYUI_COMMIT}" > /opt/ComfyUI/.source-commit \
 && rm -rf /tmp/rc

# Every Python package at its pinned version (--no-deps). Every package of the base is a constraint, so the build fails
# instead of replacing one: Kaniko's --use-new-run does not keep a deleted base file deleted, so a replaced base
# package would leave two versions in the image.
COPY requirements.txt /tmp/rc/
RUN python3 -m pip freeze --all | grep -E '^[A-Za-z0-9_.-]+==' > /tmp/rc/base-constraints.txt \
 && pip install --no-cache-dir --no-deps -c /tmp/rc/base-constraints.txt -r /tmp/rc/requirements.txt \
 && python3 -c 'import torch; assert torch.version.hip, torch.__version__; print("torch", torch.__version__, "hip", torch.version.hip)' \
 && rm -rf /tmp/rc /root/.cache

# OpenSSH server baked in, so Radeon Cloud's SSH setup finds sshd and skips its launch-time apt install
# (which depends on the Ubuntu archive being fast from the cluster). Host keys are generated per instance.
COPY add_openssh.sh /tmp/add_openssh.sh
RUN sh /tmp/add_openssh.sh && rm -f /tmp/add_openssh.sh

# SSH sessions keep only the image's toolchain variables (tools/keep_image_env.sh), so set these two there as well:
# login shells read /etc/profile.d, and `ssh host cmd` the first line of /etc/bash.bashrc.
RUN printf '[ -n "${COMFYUI_DIR+x}" ] || export COMFYUI_DIR=%s\n[ -n "${GRADIO_ANALYTICS_ENABLED+x}" ] || export GRADIO_ANALYTICS_ENABLED=%s\n' \
      "$COMFYUI_DIR" "$GRADIO_ANALYTICS_ENABLED" > /etc/profile.d/zz-local-inpainting-env.sh \
 && { echo '[ -r /etc/profile.d/zz-local-inpainting-env.sh ] && . /etc/profile.d/zz-local-inpainting-env.sh  # local-inpainting'; \
      cat /etc/bash.bashrc; } > /tmp/bash.bashrc \
 && cat /tmp/bash.bashrc > /etc/bash.bashrc && rm -f /tmp/bash.bashrc

# Radeon Cloud's launch step pip-installs JupyterLab into any image that lacks a compatible one (18-188 s per launch).
# Bake it in, pinned, without changing anything already installed (add_jupyterlab.sh; the smoke verifies both).
COPY add_jupyterlab.sh /tmp/add_jupyterlab.sh
RUN sh /tmp/add_jupyterlab.sh && rm -f /tmp/add_jupyterlab.sh

# JupyterLab terminals start "$SHELL -l" and fall back to sh when SHELL is unset (no history, no tab completion).
ENV SHELL=/bin/bash

# Use rocBLAS, not hipBLASLt, for torch matmuls on the W7900D (gfx1100); see images/comfyui/Dockerfile.
# smoke_lib.sh torch_gemm_floor checks it.
ENV TORCH_BLAS_PREFER_HIPBLASLT=0
