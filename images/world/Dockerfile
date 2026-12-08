# world: Creative Factory's world app (/apps/world/, vivienfanghuagood/minimax-h3-gateway#110) on ABot-World 0.5 Iris,
# 5 x W7900D: Ulysses sequence parallelism over 4 cards, decode on a 5th, hk's pinned GEMM decisions, the window-key
# RoPE cache (kwin). Creative Factory deploys rc/world@<digest> with the weights on the model store (read-only), so
# nothing here or at start downloads anything.
#
# The build runs no app code: it checks sha256 and unpacks two Harbor build inputs, installs one wheel with
# --no-deps --no-index, copies the app and applies two patches. README.md says what the inputs are and how to remake them.
#
# Built by the apps job of radeon-cloud-images#97, which points creative-apps/ at Harbor; not by release.py. Not built
# yet: the two inputs carry zero digests until rc-images has pushed them (README.md, "Pending").
# The base: ROCm 7.2.1, Python 3.12 and Ubuntu 24.04 as in wm4's image, whose torch 2.9.1+rocm7.2.1 links them.
FROM docker.io/rocm/pytorch:rocm7.2.1_ubuntu24.04_py3.12_pytorch_release_2.9.1@sha256:96a2fb24dec9896e2f8238178f0c49d0dcc4c7dcc597be09e4564316bd86d191

# 1. world-runtime: /opt/venv (torch, SGLang's deps), /opt/sglang-src, /opt/abot-world (bb5303eb) and hk-dsl 0.9.24,
#    exported from wm4's serving image sglang-radeon-abot@sha256:6adb0654…36bb02 without antlr4 (step 3).
ARG WORLD_RUNTIME_SHA256=5a303e990f6c01023fc87b160cbff8fdace6149a3299b45d48cc3c6afd054d76
COPY --from=creative-apps/artifacts/world-runtime@sha256:0000000000000000000000000000000000000000000000000000000000000000 /artifact/world-runtime.tar /tmp/rc/world-runtime.tar
# the base's own /opt/venv goes: the runtime's is wm4's whole, not merged into another
RUN echo "${WORLD_RUNTIME_SHA256}  /tmp/rc/world-runtime.tar" | sha256sum -c - \
 && rm -rf /opt/venv \
 && tar -C / -xf /tmp/rc/world-runtime.tar \
 && rm /tmp/rc/world-runtime.tar

# 2. world-hk-pin: wm6's hkcache-pin (hk's GEMM decisions for the shard sizes, WM6_HK_MIN_M=512), without rank*;
#    the pod copies it to /cache/hk once and makes one copy per rank, so nothing is timed at start. hk wrote it as
#    root with 0700 directories; uid 10001 has to read it.
ARG WORLD_HK_PIN_SHA256=3ad3dc94c94adfa219350e70b96c8a8d301e553d2d7c95ba844f34a3b53b9d85
COPY --from=creative-apps/artifacts/world-hk-pin@sha256:0000000000000000000000000000000000000000000000000000000000000000 /artifact/world-hk-pin.tar /tmp/rc/world-hk-pin.tar
RUN echo "${WORLD_HK_PIN_SHA256}  /tmp/rc/world-hk-pin.tar" | sha256sum -c - \
 && mkdir -p /opt/world-hk && tar -C /opt/world-hk -xf /tmp/rc/world-hk-pin.tar \
 && chmod -R a+rX /opt/world-hk \
 && test -d /opt/world-hk/autotune && ! ls -d /opt/world-hk/rank* 2>/dev/null \
 && rm -rf /tmp/rc

# 3. antlr4-python3-runtime 4.9.3 (Iris's omegaconf), the one dependency PyPI has only as an sdist: a wheel built once
#    outside this build (README.md), pinned by sha256.
COPY requirements.txt /tmp/world/requirements.txt
COPY wheels/ /tmp/world/wheels/
RUN /opt/venv/bin/pip install --no-cache-dir --no-deps --no-index --require-hashes --find-links /tmp/world/wheels \
      -r /tmp/world/requirements.txt

# 4. The app (cr13's world_app and page, wm2's hk_route, wm6's ulysses and pin) and wm4's kwin.patch against the
#    image's causal_model.py; the patch does nothing unless ABOT_KWIN_CACHE=1. The checkpoint link is where Iris's
#    relative config paths look; the pod mounts the store's version there.
#    t5-weights-only.patch makes the T5 encoder load like the other three checkpoint pickles, with weights_only=True
#    (its data.pkl only names OrderedDict, BFloat16Storage and _rebuild_tensor_v2; README.md).
COPY kwin.patch t5-weights-only.patch /tmp/world/
COPY app/ /opt/world-app/
RUN patch /opt/abot-world/abot_world/iris/wan/modules/causal_model.py /tmp/world/kwin.patch \
 && grep -q _KWIN_CACHE_ENABLED /opt/abot-world/abot_world/iris/wan/modules/causal_model.py \
 && patch /opt/abot-world/abot_world/iris/utils/wan_wrapper.py /tmp/world/t5-weights-only.patch \
 && ! grep -q weights_only=False /opt/abot-world/abot_world/iris/utils/wan_wrapper.py \
 && mkdir -p /opt/abot-world/checkpoints \
 && ln -s /models/ABot-World-0-5-5B-Iris /opt/abot-world/checkpoints/ABot-World-0-5-5B-Iris \
 && chmod 0755 /opt/world-app/start.sh \
 && useradd --uid 10001 --user-group --no-create-home --home-dir /tmp world \
 && rm -rf /tmp/world

ENV PATH=/opt/venv/bin:$PATH \
    PYTHONPATH=/opt/world-app:/opt/abot-world \
    HK_CACHE_DIR=/cache/hk \
    MIOPEN_USER_DB_PATH=/cache/miopen \
    TRITON_CACHE_DIR=/cache/triton \
    HF_HOME=/cache/hf \
    HF_HUB_OFFLINE=1 \
    ABOT_KWIN_CACHE=1 \
    WM6_HK_MIN_M=512 \
    SGLANG_USE_AITER=0 \
    HK_VOPD_GATE=fix \
    PYTORCH_ALLOC_CONF=expandable_segments:True \
    TOKENIZERS_PARALLELISM=false \
    PYTHONUNBUFFERED=1 \
    NCCL_DEBUG=WARN \
    PORT=7860 \
    USER=world

USER 10001
WORKDIR /opt/abot-world
EXPOSE 7860
CMD ["/opt/world-app/start.sh"]
