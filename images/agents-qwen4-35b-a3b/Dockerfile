# Radeon Cloud Agents, the image for Qwen4-35B-A3B: Strata's y-stack engine (our RDNA3 engine, the build images/tf-strata
# serves for Token Factory) with the model's prepared files, plus the same Agents layer as images/agents-cpu: the
# supervisor (the one server in an agent's pod) and the four agent harnesses at fixed versions (Claude Code, Codex,
# OpenCode, DeepSeek Harness). One image per model (Radeon-Cloud-Agents issue #8): an Agents release names this image
# under the key `qwen4-35b-a3b`, images/agents-qwen38-flash-next under `qwen38-flash-next` and images/agents-cpu under
# `cpu`. Not a notebook image: Agents pods run this image's command (the supervisor), or
# `python -m radeon_agents.supervisor.strata_serve` to serve the model only. No JupyterLab.
# The default user is root, as in images/agents-qwen38-flash-next (owner decision 12-02), so there is no USER line.
#
# The base is the one images/tf-strata uses: the public ROCm 7.2.4 dev image on Ubuntu 24.04. The engine bundle is built
# and checked against ROCm 7.2.4. The Agents layer goes on top, and the build checks that it leaves Strata's libraries
# untouched (step 3).
FROM docker.io/rocm/dev-ubuntu-24.04:7.2.4-complete@sha256:92f309c51b52cef8762867848f1529dee821624f23cd5df38455e819538f762f

# Mirrors, measured from the build namespace on 12-02 (two rounds, a 7.4 MB .deb and a 16.5 MB wheel): Huawei Cloud gave
# 18 MB/s (Ubuntu) and 92-104 MB/s (PyPI) where mirrors.aliyun.com gave 0.1 MB/s for both, which made one build take
# hours (CI 12-02: 118 MB of .debs in 19 min, a pip read timeout). Neither is kept in the image.
ARG APT_MIRROR=mirrors.huaweicloud.com
# The build passes PIP_INDEX_URL (tools/release.py, today Aliyun); this image's pip steps use AGENTS_PIP_INDEX_URL,
# measured above. Set it empty to use the build's own index instead; the steps below never leave pip without an index,
# because pypi.org is not reachable from the build cluster.
ARG PIP_INDEX_URL
ARG AGENTS_PIP_INDEX_URL=https://repo.huaweicloud.com/repository/pypi/simple/

# 1. System packages from the Ubuntu archive only (add_packages.sh) and the SSH server (add_openssh.sh). Done before
#    strata records the libraries it loads, so the check that the Agents layer changes none of them stays exact.
#    add_packages.sh, add_openssh.sh, add_agents.sh, fetch.py and the npm-* files are the same files as in
#    images/agents-cpu (tools/release.py sends one image folder as the build context, so they cannot be shared);
#    tools/check_agents_shared.py fails the PR check when the two copies differ.
#    e2fsprogs: the pod's init container formats the agent's temporary disk (mkfs.ext4), as in RCI's notebook pods.
COPY add_packages.sh add_openssh.sh /tmp/rc/
RUN sh /tmp/rc/add_packages.sh python3-venv git ripgrep xz-utils ca-certificates curl e2fsprogs \
        libelf1 libdrm2 libdrm-amdgpu1 libnuma1 zlib1g libzstd1 && \
    sh /tmp/rc/add_openssh.sh && \
    rm -rf /tmp/rc

# 2. Strata first: the y-stack engine bundle images/tf-strata installs (fork re6/y-ship 07c6775e8, build #2 plus the
#    y-stack decode switches, each off unless set: fused HC, fast router, Q4 heads, QSA append, RSG, DFlash2 in Q4, ...),
#    as a sha-pinned file image in our Harbor; add_strata.sh checks its sha256 again. Written without a registry, like
#    FROM: tools/release.py points `rc-artifacts/...` at our Harbor at build time (repo README: "Build inputs from Harbor").
#    The serving folder /opt/b0/qwen4-y1 follows the b0 bundle's contract (run.sh reads B0_MODEL, B0_APP, ...; the
#    supervisor writes its catalog's slots and context into its own copy): run.sh, render.py and b0_serve.py are the b0
#    bundle's, b0-qwen4.json.in is images/tf-strata's armC config.template.json with the y-stack switches qwen4-s0 runs
#    (RC-2, qwen4-serving, 12-11) and this image's paths, two slots of 524288 tokens.
#    add_strata.sh records the libraries the engine resolves in /opt/b0/libs.before, before the Agents layer.
ARG STRATA_SERVING=qwen4-y1
ARG STRATA_TGZ_SHA256=258d43b75bf5121c03fdec4dbe272342be72497eb6fe6a720314ddb84bf1cc58
ARG STRATA_DF2_VOCAB_SHA256=e974b4e50c7be83d27b0d75dacd54f5f6f7f48a8a784decc799619acf838c48f
COPY --from=rc-artifacts/strata-tf-bundle@sha256:d51ea0ab3981fd37b0019f042749aa3f4ad82df99c376db8726d9ad71e48d804 /bundle/strata.tgz /tmp/strata/strata.tgz
COPY add_strata.sh run.sh render.py b0_serve.py b0-qwen4.json.in requirements-extra.txt /tmp/rc/
RUN PIP_INDEX_URL=${AGENTS_PIP_INDEX_URL:-$PIP_INDEX_URL} PIP_DEFAULT_TIMEOUT=120 PIP_RETRIES=10 sh /tmp/rc/add_strata.sh && rm -rf /tmp/rc && \
    echo "re6/y-ship 07c6775e8 + strata-numa d576080cc strata.tgz ${STRATA_TGZ_SHA256}" > /opt/strata/VERSION
#    Qwen4-35B-A3B's files that strata serves from beside the Q8_0 GGUF, one sha-pinned Harbor build input: the stage
#    images/tf-strata pins (strata-stage-16a96389c: the pack with its tokenizer, the MTP runtime mtp-rt/ and
#    expert-profile-40x256.bin, 13 files listed in its SHA256SUMS) and the DFlash2 draft pack df2-q8_0.pack, as they are
#    on wx-k8s-prod-s-037 under /nvme0/data/qwen4-20261205/qwen4-35b-a3b. gguf.txt names the GGUF they were made from
#    (sha256, size, name): the Agents supervisor serves the model only from a copy whose name and size match it.
#    The checks: SHA256SUMS, df2-q8_0.pack and gguf.txt are the pinned ones, every file matches SHA256SUMS, and nothing
#    else is in the folder. Built on wx-k8s-prod-s-037 on 12-11 from those files (pins checked there), pushed as
#    rc-artifacts/strata-model-files-qwen4:16a96389c; gguf.txt names sha256 346e6363... of the 59402710432-byte GGUF.
ARG STRATA_FILES_SUMS_SHA256=1bf4e7c020fa30c45e0edc5aec277b2e1cf57d838d09dcd460d4b048fbbcc246
ARG STRATA_FILES_DF2_SHA256=1893319cd75f00ca72338a63bba42c810de7d9a02e38481a47026856fd835284
ARG STRATA_FILES_GGUF_SHA256=72d71362c4d4e2e4e8b6ff94e749031fdf032905f2c2eadbdf167f60258309f0
COPY --from=rc-artifacts/strata-model-files-qwen4@sha256:090dac1e1772bddc25c2e471a01e4888fb38b018fe5b86c397246aebf43c9d72 /artifact/ /opt/strata/models/qwen4-35b-a3b/
RUN cd /opt/strata/models/qwen4-35b-a3b && printf '%s\n' \
      "${STRATA_FILES_SUMS_SHA256}  SHA256SUMS" "${STRATA_FILES_DF2_SHA256}  df2-q8_0.pack" \
      "${STRATA_FILES_GGUF_SHA256}  gguf.txt" | sha256sum -c - && \
    sha256sum -c SHA256SUMS && \
    test "$(find . -type f | wc -l)" = "$(( $(wc -l < SHA256SUMS) + 3 ))" && test "$(wc -l < gguf.txt)" = 1 && \
    chmod -R a+rX,go-w /opt/strata/models

# pip: PIP_DEFAULT_TIMEOUT/PIP_RETRIES on each pip step, for this build only (not ENV): the PyPI mirror stalled for more than
#    pip's 15 s on 12-02 (CI: ReadTimeoutError from mirrors.aliyun.com).
# 3. The harnesses and the supervisor (add_agents.sh). Versions as Radeon-Cloud-Agents deploy/direct/render.py VERSIONS.
#    The supervisor artifact is built in Radeon-Cloud-Agents (deploy/artifact/build.py: src/radeon_agents, web/ and the
#    Python lock of one commit, as one tar with a fixed sha256) and pushed to Harbor as rc-artifacts/agents-supervisor.
#    Current: agents-supervisor:0.1.0-2a9e995 (Radeon-Cloud-Agents commit 2a9e995). To update, rebuild the artifact from the
#    new commit, push it the same way, and change the digest and SUPERVISOR_SHA256 together.
ARG CLAUDE_VERSION=2.1.336
ARG CODEX_VERSION=0.174.0
ARG OPENCODE_VERSION=1.19.6
ARG DSH_VERSION=0.2.2-rc.5
ARG NODE_VERSION=24.11.1
ARG NODE_SHA256=60e3b0a8500819514aca603487c254298cd776de0698d3cd08f11dba5b8289a8
ARG NODE_MIRROR=https://npmmirror.com/mirrors/node
ARG NPM_REGISTRY=https://registry.npmmirror.com
ARG SUPERVISOR_SHA256=655ce0fc6695c4305dd9edd6c4831e18be952ff71b3d3da2a04cb68c26551e72
COPY --from=rc-artifacts/agents-supervisor@sha256:e1a7949e7109e97c9c89103f6b5b915927eb7a699ff789130023473b75d38c4a /artifact/supervisor.tar /tmp/rc/supervisor.tar
COPY add_agents.sh fetch.py npm-agents.package.json npm-agents.package-lock.json npm-dsh.package.json npm-dsh.package-lock.json /tmp/rc/
RUN PIP_INDEX_URL=${AGENTS_PIP_INDEX_URL:-$PIP_INDEX_URL} PIP_DEFAULT_TIMEOUT=120 PIP_RETRIES=10 sh /tmp/rc/add_agents.sh && rm -rf /tmp/rc
#    strata is unchanged by the Agents layer: the same libraries, the same files as add_strata.sh recorded.
RUN ldd /opt/b0/current/bin/strata | awk '$2 == "=>" && $3 ~ /^\// {print $1, $3}' | while read -r name path; do \
      echo "$name $(readlink -f "$path") $(sha256sum "$(readlink -f "$path")" | cut -d' ' -f1)"; done > /tmp/libs.after && \
    diff /opt/b0/libs.before /tmp/libs.after && rm -f /tmp/libs.after && \
    echo "strata's libraries unchanged ($(wc -l < /opt/b0/libs.before) libraries, paths and sha256)"

# Runtime settings. No LD_LIBRARY_PATH: the engine loads ROCm 7.2.4 from /opt/rocm through the system loader.
# AGENTS_SSH_PORT: the supervisor's sshd listens on 2222; the Agents side maps its Service port 22 to it.
# B0_APP/B0_PY: where the supervisor and /opt/b0/current/run.sh find Strata's server and its Python. The per-launch
# settings are not ENV here: the supervisor passes B0_MODEL, B0_HOST, B0_PORT and B0_LOG itself, and starts run.sh from
# its own copy of /opt/b0/current with the slots and context of the Agents catalog written in
# (Radeon-Cloud-Agents supervisor/strata_serve.py; /opt/b0 itself is never changed). Strata is always called by its
# loopback address here, as in images/agents-qwen38-flash-next: so no STRATA_ALLOWED_HOSTS and no STRATA_API_KEY.
ENV PATH=/opt/agents/bin:${PATH} \
    AGENTS_SSH_PORT=2222 \
    B0_APP=/opt/strata/control B0_PY=/opt/strata/venv/bin/python \
    HSA_DISABLE_COREDUMP_ON_EXCEPTION=1 \
    SHELL=/bin/bash
EXPOSE 2222
CMD ["/opt/agents/venv/bin/python", "-m", "radeon_agents.supervisor.main"]

# SSH sessions keep this image's environment: tools/release.py adds that step to every image (tools/keep_image_env.sh).
