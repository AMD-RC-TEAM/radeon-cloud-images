# world: Creative Factory's world app (/apps/world/, vivienfanghuagood/minimax-h3-gateway#110) on ABot-World 0.5 Iris,
# 5 x W7900D: Ulysses sequence parallelism over 4 cards, decode on a 5th, hk's pinned GEMM decisions, the window-key
# RoPE cache (kwin). Creative Factory deploys rc/world@<digest> with the weights on the model store (read-only), so
# nothing here or at start downloads anything.
#
# The build runs no app code and nothing from its inputs: it checks two Harbor build inputs (sha256 and member list)
# and unpacks them, unpacks one pinned wheel without pip, copies the app and applies three patches, all with the base's
# own tools. README.md says what the inputs are, where they come from and how to remake them.
#
# Built by pr-check/release as rc/world, with code-owner review (radeon-cloud-images#101).
# The base: ROCm 7.2.1, Python 3.12 and Ubuntu 24.04 as in wm4's image, whose torch 2.9.1+rocm7.2.1 links them.
FROM docker.io/rocm/pytorch:rocm7.2.1_ubuntu24.04_py3.12_pytorch_release_2.9.1@sha256:96a2fb24dec9896e2f8238178f0c49d0dcc4c7dcc597be09e4564316bd86d191

# The base's PATH starts with /opt/venv/bin, which world-runtime replaces. No RUN here, nor the one release.py adds
# after the last line, looks a command up under /opt: every command below is named by its /usr path, the PATH has
# no /opt/venv/bin and /opt/rocm/bin (the base's) comes last. start.sh puts /opt/venv/bin first for the app.
ENV PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin:/opt/rocm/bin

# 1. world-runtime: /opt/venv (torch, SGLang's deps), /opt/sglang-src, /opt/abot-world (bb5303eb) and hk-dsl 0.9.24,
#    exported from wm4's serving image sglang-radeon-abot@sha256:6adb0654…36bb02 without antlr4 (step 3).
#    Before anything is unpacked, the base's own tar lists the members and members.py (run by the base's python, -I -S)
#    refuses any outside those three directories, absolute or with .., a device, a setuid/setgid bit, or a link that
#    resolves outside (the venv's interpreter, a link to the base's python3.12, is the one exception). The listing is
#    pinned too, and stays in the image as the runtime's inventory.
ARG WORLD_RUNTIME_SHA256=5a303e990f6c01023fc87b160cbff8fdace6149a3299b45d48cc3c6afd054d76
ARG WORLD_RUNTIME_MEMBERS_SHA256=39560336bff707ac7c1a7c702ccef4512951c9213faa33e25db6c705fac9f81b
COPY --from=rc-artifacts/world-runtime@sha256:7f1d9dc296137644574920bcefd847c38d65a918490378728d9242fe98b8ebdc /artifact/world-runtime.tar /tmp/rc/world-runtime.tar
COPY members.py /tmp/rc/members.py
RUN cd /tmp/rc \
 && echo "${WORLD_RUNTIME_SHA256}  world-runtime.tar" | /usr/bin/sha256sum -c - \
 && LC_ALL=C TZ=UTC /usr/bin/tar --numeric-owner --utc -tvf world-runtime.tar > world-runtime.members \
 && echo "${WORLD_RUNTIME_MEMBERS_SHA256}  world-runtime.members" | /usr/bin/sha256sum -c - \
 && ! /usr/bin/grep -qi antlr4 world-runtime.members \
 && /usr/bin/python3.12 -I -S members.py --root / --dir /opt/venv --dir /opt/sglang-src --dir /opt/abot-world \
      --link /opt/venv/bin/python3.12=/usr/bin/python3.12 < world-runtime.members \
 && /usr/bin/rm -rf /opt/venv /opt/sglang-src /opt/abot-world \
 && /usr/bin/tar -C / -xf world-runtime.tar \
 && /usr/bin/mkdir -p /usr/share/world \
 && /usr/bin/mv world-runtime.members /usr/share/world/ \
 && /usr/bin/rm world-runtime.tar

# 2. world-hk-pin: wm6's hkcache-pin (hk's GEMM decisions for the shard sizes, WM6_HK_MIN_M=512), without rank*;
#    the pod copies it to /cache/hk once and makes one copy per rank, so nothing is timed at start. Checked like
#    step 1, every member under /opt/world-hk. hk wrote it as root with 0700 directories; uid 10001 has to read it.
ARG WORLD_HK_PIN_SHA256=3ad3dc94c94adfa219350e70b96c8a8d301e553d2d7c95ba844f34a3b53b9d85
ARG WORLD_HK_PIN_MEMBERS_SHA256=11f434c1b5c0493e4d0fff1fd47733f7cc65399752e2fe75b542bf9591465c2f
COPY --from=rc-artifacts/world-hk-pin@sha256:f7780fcfd602e68cab25afa611e18c2775cf57a2013f6bcabf8d1da79a63bd60 /artifact/world-hk-pin.tar /tmp/rc/world-hk-pin.tar
RUN cd /tmp/rc \
 && echo "${WORLD_HK_PIN_SHA256}  world-hk-pin.tar" | /usr/bin/sha256sum -c - \
 && LC_ALL=C TZ=UTC /usr/bin/tar --numeric-owner --utc -tvf world-hk-pin.tar > world-hk-pin.members \
 && echo "${WORLD_HK_PIN_MEMBERS_SHA256}  world-hk-pin.members" | /usr/bin/sha256sum -c - \
 && /usr/bin/python3.12 -I -S members.py --root /opt/world-hk --dir /opt/world-hk < world-hk-pin.members \
 && /usr/bin/mkdir -p /opt/world-hk \
 && /usr/bin/tar -C /opt/world-hk -xf world-hk-pin.tar \
 && /usr/bin/chmod -R a+rX /opt/world-hk \
 && test -d /opt/world-hk/autotune && ! /usr/bin/ls -d /opt/world-hk/rank* 2>/dev/null \
 && /usr/bin/mv world-hk-pin.members /usr/share/world/ \
 && cd / && /usr/bin/rm -rf /tmp/rc

# 3. antlr4-python3-runtime 4.9.3 (Iris's omegaconf), the one dependency PyPI has only as an sdist: a wheel built once
#    outside this build (README.md), pinned by sha256 and unpacked into the venv by the base's python, without pip.
#    Its scripts (pygrun) are left out; INSTALLER says how it got there.
ARG ANTLR4_WHEEL_SHA256=d2602315d7b74ccc7096d3be972280426f1bf5b701603092409fca2d29a21da2
COPY wheels/antlr4_python3_runtime-4.9.3-py3-none-any.whl /tmp/world/
RUN echo "${ANTLR4_WHEEL_SHA256}  /tmp/world/antlr4_python3_runtime-4.9.3-py3-none-any.whl" | /usr/bin/sha256sum -c - \
 && /usr/bin/python3.12 -I -S -m zipfile -e /tmp/world/antlr4_python3_runtime-4.9.3-py3-none-any.whl \
      /opt/venv/lib/python3.12/site-packages/ \
 && /usr/bin/rm -rf /opt/venv/lib/python3.12/site-packages/antlr4_python3_runtime-4.9.3.data \
 && echo zipfile > /opt/venv/lib/python3.12/site-packages/antlr4_python3_runtime-4.9.3.dist-info/INSTALLER

# 4. The app (cr13's world_app and page, wm2's hk_route, wm6's ulysses and pin, wm7's hooks) and wm4's kwin.patch
#    against the image's causal_model.py; the patch does nothing unless ABOT_KWIN_CACHE=1. The checkpoint link is where
#    Iris's relative config paths look; the pod mounts the store's version there.
#    t5-weights-only.patch makes the T5 encoder load like the other three checkpoint pickles, with weights_only=True
#    (its data.pkl only names OrderedDict, BFloat16Storage and _rebuild_tensor_v2; README.md).
#    wm7's nosync.patch (attention.py, causal_model.py) does nothing unless WM7_NOSYNC=1 (app/world_app/tuning.py).
COPY kwin.patch t5-weights-only.patch nosync.patch /tmp/world/
COPY app/ /opt/world-app/
RUN /usr/bin/patch /opt/abot-world/abot_world/iris/wan/modules/causal_model.py /tmp/world/kwin.patch \
 && /usr/bin/grep -q _KWIN_CACHE_ENABLED /opt/abot-world/abot_world/iris/wan/modules/causal_model.py \
 && /usr/bin/patch /opt/abot-world/abot_world/iris/utils/wan_wrapper.py /tmp/world/t5-weights-only.patch \
 && ! /usr/bin/grep -q weights_only=False /opt/abot-world/abot_world/iris/utils/wan_wrapper.py \
 && /usr/bin/patch -p1 -d /opt/abot-world -i /tmp/world/nosync.patch \
 && /usr/bin/grep -q _WM7_NOSYNC /opt/abot-world/abot_world/iris/wan/modules/attention.py \
 && /usr/bin/grep -q _WM7_NOSYNC /opt/abot-world/abot_world/iris/wan/modules/causal_model.py \
 && /usr/bin/mkdir -p /opt/abot-world/checkpoints \
 && /usr/bin/ln -s /models/ABot-World-0-5-5B-Iris /opt/abot-world/checkpoints/ABot-World-0-5-5B-Iris \
 && /usr/bin/chmod 0755 /opt/world-app/start.sh \
 && /usr/sbin/useradd --uid 10001 --user-group --no-create-home --home-dir /tmp world \
 && /usr/bin/rm -rf /tmp/world

ENV PYTHONPATH=/opt/world-app:/opt/abot-world \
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
