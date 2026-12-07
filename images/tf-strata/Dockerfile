# Strata OpenAI-compatible server for Token Factory: Qwen4-35B-A3B on the Radeon PRO W7900D (gfx1100), radeon-engine5's
# serving config "armC" (GR on, MTP depth 1). Infra serving image, not a notebook image; build and gate only until the
# llama.cpp canary has run clean. The engine is built by radeon-engine5 from the private fork (re4/df2-batch-overlap @aebe739d0 = fuse-comb1 99d8ac9b4 + batched DF2 overlap (off by default): DFlash2 engine + router fusion, PRE75 fold, Q6_K kernels, fuse-1, /health restart, /render; build/strata-numa = radeon-engine4's CPU-slice wrapper d576080cc)
# and comes in as a sha-pinned file image; the model and its derived Strata files are mounted read-only (see tf-serve).
FROM docker.io/rocm/dev-ubuntu-24.04:7.2.4-complete@sha256:92f309c51b52cef8762867848f1529dee821624f23cd5df38455e819538f762f

ARG APT_MIRROR=mirrors.aliyun.com
ARG PIP_INDEX_URL
ARG STRATA_TGZ_SHA256=dd309054cefd623838dd3cf5517bcd783daf89ad6a9678638fab0babe616e21e

COPY --from=rc-artifacts/strata-tf-bundle@sha256:c93402c05abaeb616afa87e30bfdb324435eb0fbfbba6eefdeb0e56308dedc86 /bundle/strata.tgz /tmp/rc/strata.tgz
COPY tf-serve stage_config.py config.template.json requirements-extra.txt /tmp/rc/
RUN sed -i -e "s@//[a-z.]*archive.ubuntu.com@//${APT_MIRROR}@g" -e "s@//security.ubuntu.com@//${APT_MIRROR}@g" \
        /etc/apt/sources.list.d/ubuntu.sources 2>/dev/null || true; \
    DEBIAN_FRONTEND=noninteractive apt-get update && \
    DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
        python3-venv curl libelf1 libdrm2 libdrm-amdgpu1 libnuma1 zlib1g libzstd1 && \
    rm -rf /var/lib/apt/lists/* && \
    echo "${STRATA_TGZ_SHA256}  /tmp/rc/strata.tgz" | sha256sum -c - && \
    mkdir -p /opt/strata /tmp/rc/x && tar -xzf /tmp/rc/strata.tgz -C /tmp/rc/x && \
    mkdir -p /opt/strata/build && cp -a /tmp/rc/x/build/strata /tmp/rc/x/build/strata-numa /opt/strata/build/ && \
    cp -a /tmp/rc/x/control /opt/strata/control && \
    chown -R root:root /opt/strata && chmod -R a+rX,go-w /opt/strata && \
    python3 -m venv /opt/strata/venv && \
    /opt/strata/venv/bin/pip install --no-cache-dir -r /opt/strata/control/requirements.txt -r /tmp/rc/requirements-extra.txt && \
    /opt/strata/venv/bin/pip check && \
    install -m 0755 /tmp/rc/tf-serve /usr/local/bin/tf-serve && \
    install -m 0644 /tmp/rc/stage_config.py /opt/strata/stage_config.py && \
    install -m 0644 /tmp/rc/config.template.json /opt/strata/config.template.json && \
    echo "re4/df2-batch-overlap aebe739d0 + strata-numa d576080cc strata.tgz ${STRATA_TGZ_SHA256}" > /opt/strata/VERSION && \
    rm -rf /tmp/rc && \
    ! ldd /opt/strata/build/strata | grep "not found"

ENV PATH=/opt/strata/venv/bin:/opt/rocm/bin:${PATH} \
    HSA_DISABLE_COREDUMP_ON_EXCEPTION=1 TMPDIR=/tmp \
    MODEL=/models/qwen4-35b-a3b/Qwen4-35B-A3B-Q8_0.gguf \
    STRATA_MODEL_SIZE=59402710432 \
    STRATA_MODEL_HEAD_SHA256=cb39d7a186301faaed951f885c99fb049dbc608c471db2b00988cfec9724bbee \
    STRATA_STAGE=/models/qwen4-35b-a3b/strata-stage-16a96389c \
    STRATA_DF2_PACK=/models/qwen4-35b-a3b/df2-q8_0.pack \
    STRATA_DF2_SHA256=1893319cd75f00ca72338a63bba42c810de7d9a02e38481a47026856fd835284 \
    STRATA_STAGE_SUMS_SHA256=1bf4e7c020fa30c45e0edc5aec277b2e1cf57d838d09dcd460d4b048fbbcc246 \
    STRATA_RUN_DIR=/tmp/strata STRATA_PORT=8000 STRATA_CONV_CACHE_MIB=24576 STRATA_CPUSLICE=0
EXPOSE 8000
CMD ["tf-serve"]
