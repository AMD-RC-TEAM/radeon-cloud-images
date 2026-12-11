# ABot-World 0.5 Iris realtime serving image on SGLang-Diffusion, hk on.
#
# The hk serving base (hk-dsl 0.9.24, its SGLang-Diffusion boot hook
# installed) plus one layer: ABot-World's sources at ABOT_COMMIT, the four
# packages its Iris path imports that the base lacks, and two patches.
# Nothing the base already ships is upgraded or downgraded -- the base's
# transformers 5.12.1 / numpy 2.3.5 stay, although ABot pins older ones --
# so SGLang keeps the exact environment it was released with.
#
# The base is pinned by digest, never by tag: anyone with the shared
# Harbor account can move a tag. The ABot tarball and the wheels are
# pinned by sha256 for the same reason; README.md shows how each was made.
#
# Build on 0004 (the only host that reaches Harbor); see README.md.
ARG BASE=<pull registry>/radeon-cloud-global/sglang-radeon@sha256:a957b789094ea03eeff1ca2338c5aa67a5c209e6bea7f15c6f59907f34f052ae
FROM ${BASE}
# Re-declared: an ARG before FROM is out of scope after it, and the labels
# below would otherwise be empty.
ARG BASE

ARG ABOT_COMMIT=bb5303ebf3b4a85c80ce471a66072f4a7ff41ba9
ARG ABOT_TAR=abot-world-bb5303eb.tar
ARG ABOT_TAR_SHA256=2f6275b662f8bdbe0a9fd061e1bea77344a5b805242afabf95f09857e8496d55

COPY ${ABOT_TAR} wheels.sha256 /tmp/abot/
COPY wheels/ /tmp/abot/wheels/
COPY patches/ /tmp/abot/patches/

# 0001 adds the AbotWorldIrisPipeline to the base's SGLang tree (an
# editable install, so the patched sources are what runs). 0002 makes
# ABot's FlashAttention probe see that the base's flash_attn is only a
# namespace package (it holds the CuTe DSL), so ABot falls back to SDPA.
#
# --no-deps: everything else ABot imports is already in the base, and
# letting pip resolve would replace transformers/numpy underneath SGLang.
# antlr4-python3-runtime ships only an sdist; --no-build-isolation builds
# it with the base's setuptools instead of fetching one.
# ABot is put on sys.path with a .pth rather than `pip install -e`, which
# would resolve its pinned requirements. The checks stop short of importing
# ABot's pipeline or SGLang's: both query the GPU at import time and a build
# host has none, so a dependency the base lacks shows up at the first serve
# on a test card, not here. Byte-compiling still catches a patch that left a
# file unparsable.
RUN cd /tmp/abot \
 && echo "${ABOT_TAR_SHA256}  ${ABOT_TAR}" | sha256sum -c - \
 && (cd wheels && sha256sum -c ../wheels.sha256) \
 && git -C /opt/sglang-src apply --verbose /tmp/abot/patches/0001-abot-world-iris-pipeline.patch \
 && tar -C /opt -xf "${ABOT_TAR}" \
 && git -C /opt/abot-world apply --verbose /tmp/abot/patches/0002-abot-world-flash-attn-probe.patch \
 && /opt/venv/bin/python -m pip install --no-deps --no-index --no-build-isolation \
      wheels/omegaconf-2.3.0-py3-none-any.whl \
      wheels/antlr4-python3-runtime-4.9.3.tar.gz \
      wheels/ftfy-6.3.1-py3-none-any.whl \
      wheels/accelerate-1.13.0-py3-none-any.whl \
 && echo /opt/abot-world > "$(/opt/venv/bin/python -c 'import sysconfig; print(sysconfig.get_paths()["purelib"])')/abot-world.pth" \
 && /opt/venv/bin/python -c "import importlib.util, omegaconf, ftfy, accelerate; assert importlib.util.find_spec('abot_world').origin == '/opt/abot-world/abot_world/__init__.py'" \
 && PYTHONPYCACHEPREFIX=/tmp/abot/pyc /opt/venv/bin/python -m compileall -q \
      /opt/abot-world/abot_world /opt/sglang-src/python/sglang/multimodal_gen/runtime/pipelines/abot_world \
 && rm -rf /tmp/abot

# HK_CACHE_DIR: hk's compiled kernels and its per-shape GEMM decisions;
# point it at a persistent volume in the deployment so a restart does not
# re-time every projection. HK_PATCH_SGLANG=0 keeps hk's LLM entry point
# out: this image serves diffusion only. MIOPEN_FIND_MODE=FAST: without it
# the VAE's convolution search makes a cold start take minutes.
ENV HK_CACHE_DIR=/opt/hk-cache \
    HK_PATCH_SGLANG=0 \
    MIOPEN_FIND_MODE=FAST \
    ABOT_WORLD_ROOT=/opt/abot-world

LABEL org.opencontainers.image.base.name="${BASE}" \
      io.h3gw.abot.commit="${ABOT_COMMIT}" \
      io.h3gw.abot.tar-sha256="${ABOT_TAR_SHA256}"
