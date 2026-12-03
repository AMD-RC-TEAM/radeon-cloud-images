# Radeon Cloud Agents: the workspace image of one Agents release. It holds the supervisor (the one server in an agent's
# pod), the four agent harnesses at fixed versions (Claude Code, Codex, OpenCode, DeepSeek Harness) and both model
# servers: Strata (our RDNA3 engine) and vLLM. One image = one release (Radeon-Cloud-Agents docs/target-architecture.md,
# section 5). Not a notebook image: Agents pods run this image's command (the supervisor). No JupyterLab.
# The default user is root, as in RCI's notebook images (owner decision 12-02, PR #79 review): Agents pods run as root
# with allowPrivilegeEscalation false and every capability dropped except the few the pod adds for sshd and the tools
# (today CHOWN, DAC_OVERRIDE, FOWNER, FSETID, SETGID, SETUID, KILL, NET_BIND_SERVICE, SYS_CHROOT; Radeon-Cloud-Agents
# deploy/direct/render.py). So there is no USER line and no extra user.
#
# Owner decision (12-02): the base is Strata's own, the public ROCm 7.2.1 dev image on Ubuntu 24.04, exactly as in
# images/strata-qwen38. The engine is built and measured against ROCm 7.2.1 and needs glibc 2.38, so it cannot run on
# the vLLM image (Ubuntu 22.04, glibc 2.35, ROCm 7.2.3). vLLM goes on top in its own venv, from vLLM's prebuilt
# ROCm 7.2 wheels, and the build checks that it leaves Strata's libraries untouched (add_vllm.sh).
FROM docker.io/rocm/dev-ubuntu-24.04:7.2.1-complete@sha256:3db551c4e1229aac1857ac44fcb6141bb749f41348eb572452f11279153c13c3

# Mirrors, measured from the build namespace on 12-02 (two rounds, a 7.4 MB .deb and a 16.5 MB wheel): Huawei Cloud gave
# 18 MB/s (Ubuntu) and 92-104 MB/s (PyPI) where mirrors.aliyun.com gave 0.1 MB/s for both, which made one build take
# hours (CI 12-02: 118 MB of .debs in 19 min, a pip read timeout). Neither is kept in the image.
ARG APT_MIRROR=mirrors.huaweicloud.com
# The build passes PIP_INDEX_URL (tools/release.py, today Aliyun); this image's pip steps use AGENTS_PIP_INDEX_URL,
# measured above. Set it empty to use the build's own index instead; the steps below never leave pip without an index,
# because pypi.org is not reachable from the build cluster.
ARG PIP_INDEX_URL
ARG AGENTS_PIP_INDEX_URL=https://repo.huaweicloud.com/repository/pypi/simple/

# 1. System packages from the Ubuntu archive only (add_packages.sh) and the SSH server (add_openssh.sh).
#    python3-dev: Triton compiles its small launcher with Python.h.
#    libdw1t64: libdw.so.1, which torch, vLLM, aiter and flash-attn link. It comes from elfutils with libelf1t64, which
#    strata loads, and the archive no longer has the base's build (0.190-1.1ubuntu0.1), so installing it moves libelf to
#    the archive's current 0.190 build. Done here, before strata records the libraries it loads, so the check that the
#    vLLM layer changes none of them stays exact (CI 12-02: in the vLLM step it tripped that check).
COPY add_packages.sh add_openssh.sh /tmp/rc/
RUN sh /tmp/rc/add_packages.sh python3-venv python3-dev git ripgrep xz-utils ca-certificates curl libdw1t64 && \
    sh /tmp/rc/add_openssh.sh && \
    rm -rf /tmp/rc

# 2. Strata first. The engine bundle (scripts + engine binaries) comes from a small sha-pinned image in our Harbor, not
#    from git; the sha is checked again in add_strata.sh. Bundle b0-1x-v3.6.2 (fork tag b0-1x-v3.6.2, the production
#    bundle on 12-01); its serving folder is b0/v3.6. Written without a registry, like FROM: tools/release.py points
#    `rc-artifacts/...` at our Harbor at build time (repo README: "Build inputs from Harbor").
#    add_strata.sh records the libraries the engine resolves in /opt/b0/libs.before, before anything for vLLM.
ARG STRATA_BUNDLE_VERSION=v3.6
ARG STRATA_BUNDLE_SHA256=92e7fc9fee5a4c17b4bbc008d90de6341713d0d980e24e2f222c38d05a39911e
COPY --from=rc-artifacts/strata-bundle@sha256:3c50a25796a2b203bd7f9d9cc8ce899cfc90b9b4342c9129f716673edaf87233 /bundle/context.tgz /tmp/strata/context.tgz
COPY add_strata.sh /tmp/rc/add_strata.sh
RUN PIP_INDEX_URL=${AGENTS_PIP_INDEX_URL:-$PIP_INDEX_URL} PIP_DEFAULT_TIMEOUT=120 PIP_RETRIES=10 sh /tmp/rc/add_strata.sh && rm -rf /tmp/rc
#    Qwen3.8-Flash-Next's small model files that are in neither the bundle nor the GGUF (owner decision 12-02: production's
#    own files, equal to production's SHA256SUMS of 11-29), one sha-pinned Harbor build input: expert-profile.bin (which
#    experts start resident; 48 layers x 512 experts, all 24,576 ranked; in no git tree), draft-vocab.bin and
#    hipblaslt-tuning.txt (= the fork's rdna3/draft-vocab.bin and engine/tools/hip/gfx1100-hipblaslt-100202.txt at tag
#    b0-1x-v3.6.2) and mtp-draft_vocab.bin (production's mtp/draft_vocab.bin). The Agents prepare step copies them into
#    the prepared model folder next to the pack and the MTP draft layer it builds from the GGUF.
COPY --from=rc-artifacts/strata-model-files@sha256:8df647e4ae7c5e4acbaaa8316df7b1b7f074e3941fd095cb535c632c29864ad8 /artifact/ /opt/strata/models/qwen38-flash-next/
RUN cd /opt/strata/models/qwen38-flash-next && sha256sum -c SHA256SUMS && printf '%s\n' \
      "8f59b4aa8873209dff11c11e37bcda9529a1335b724a1afeea37bf6388975baf  expert-profile.bin" \
      "e93f8cd23075d98ccdb4bf10d10c69613a25ec449afc062d0c9dbd33dfb96122  draft-vocab.bin" \
      "a594869223200c62019d3c997345e89664d5126fcbd089a44f4f95a267ad2ff3  hipblaslt-tuning.txt" \
      "b1e1d3a7a9e4bf862dcd5923ce661fb59bbd07907e594df5cf86a62ac235cb91  mtp-draft_vocab.bin" | sha256sum -c -
#    llama.cpp's gguf-py at the commit the bundle's setup.py pins (LLAMA_CPP_COMMIT): the prepare step's tools (iq_pack.py,
#    mtp_pack.py, mtp_rt.py) read GGUF with it, and only this gguf-py knows Q2_0 (type 42). Pure Python; its packages
#    (numpy, PyYAML, requests, tqdm) are in Strata's venv. The tools find it through STRATA_GGUF_PY (below).
#    The package's 11 Python files, as one tar pushed to Harbor as rc-artifacts/gguf-py (made from GitHub's files at that
#    commit; mtime 0, sorted, so the same files give the same digest), each file checked against gguf-py.txt (sha256 at
#    that commit). Not downloaded at build time: on 12-02 gh-test.anruicloud.com, jsDelivr and raw.githubusercontent.com
#    all reset the connection from build node wx-ms-w7900d-0156 (CI #9, #10), and PyPI's gguf 0.19.0 has no Q2_0.
#    For a new commit: download its gguf-py/gguf/*.py, regenerate gguf-py.txt, push the tar the same way, and change the
#    digest, GGUF_PY_SHA256 and LLAMA_CPP_COMMIT together.
ARG LLAMA_CPP_COMMIT=3cf03257f219afbe7334045ff7c6a06ac68c627d
ARG GGUF_PY_SHA256=362622e71eab90ff4cf9fa2cd8e50bcafafbac27d712c74eabe1c0a50d0a7c77
COPY --from=rc-artifacts/gguf-py@sha256:30c8f3a399434b84ee347eb15d8164865524497b3f7c79b548fe61f914e1d027 /artifact/gguf-py.tar /tmp/rc/gguf-py.tar
COPY gguf-py.txt /tmp/rc/
RUN echo "${GGUF_PY_SHA256}  /tmp/rc/gguf-py.tar" | sha256sum -c - && \
    mkdir -p /opt/strata/gguf-py && tar -xf /tmp/rc/gguf-py.tar -C /opt/strata/gguf-py --no-same-owner && \
    (cd /opt/strata/gguf-py && sha256sum -c /tmp/rc/gguf-py.txt) && \
    test "$(find /opt/strata/gguf-py -type f | wc -l)" = "$(wc -l < /tmp/rc/gguf-py.txt)" && rm -rf /tmp/rc && \
    printf '%s\n' "${LLAMA_CPP_COMMIT}" > /opt/strata/gguf-py.commit && \
    STRATA_GGUF_PY=/opt/strata/gguf-py PYTHONPATH=/opt/strata/gguf-py /opt/strata/venv/bin/python -c \
      'import gguf; assert gguf.GGMLQuantizationType(42).name == "Q2_0"; print("gguf-py", gguf.__file__)'

# pip: PIP_DEFAULT_TIMEOUT/PIP_RETRIES on each pip step, for this build only (not ENV): the PyPI mirror stalled for more than
#    pip's 15 s on 12-02 (CI: ReadTimeoutError from mirrors.aliyun.com).
# 3. vLLM 0.33.0 in its own venv /opt/vllm (add_vllm.sh): vLLM's ROCm 7.2 wheels (vllm-wheels.txt, sha256-checked) and
#    its pinned PyPI dependencies (requirements-vllm.txt), all --no-deps; the RDNA3 attention default of images/vllm.
#    rc_vllm_defaults.py/.pth are byte-identical copies of that image's (its docstring names the copies). Keep them
#    identical: a change to the attention default there belongs here too, and `diff` is the check.
#    Set VLLM_WHEELS_MIRROR to a copy of the wheel folder if wheels.vllm.ai is slow or unreachable from the build cluster.
ARG VLLM_WHEELS_MIRROR=
COPY add_packages.sh add_vllm.sh fetch.py vllm-wheels.txt requirements-vllm.txt rc_vllm_defaults.py rc_vllm_defaults.pth /tmp/rc/
RUN PIP_INDEX_URL=${AGENTS_PIP_INDEX_URL:-$PIP_INDEX_URL} PIP_DEFAULT_TIMEOUT=120 PIP_RETRIES=10 sh /tmp/rc/add_vllm.sh && rm -rf /tmp/rc

# 4. The harnesses and the supervisor (add_agents.sh). Versions as Radeon-Cloud-Agents deploy/direct/render.py VERSIONS.
#    The supervisor artifact is built in Radeon-Cloud-Agents (deploy/artifact/build.py: src/radeon_agents, web/ and the
#    Python lock of one commit, as one tar with a fixed sha256) and pushed to Harbor as rc-artifacts/agents-supervisor.
#    Current: agents-supervisor:0.1.0-39b6fde (Radeon-Cloud-Agents commit 39b6fde). To update, rebuild the artifact from the
#    new commit, push it the same way, and change the digest and SUPERVISOR_SHA256 together.
ARG CLAUDE_VERSION=2.1.329
ARG CODEX_VERSION=0.171.0
ARG OPENCODE_VERSION=1.19.6
ARG DSH_VERSION=0.2.2-rc.5
ARG NODE_VERSION=24.11.1
ARG NODE_SHA256=60e3b0a8500819514aca603487c254298cd776de0698d3cd08f11dba5b8289a8
ARG NODE_MIRROR=https://npmmirror.com/mirrors/node
ARG NPM_REGISTRY=https://registry.npmmirror.com
ARG SUPERVISOR_SHA256=deced9c1b30424b7b4d9ac348bc98feb6d1b010b911de7c520944d60c514ffd0
COPY --from=rc-artifacts/agents-supervisor@sha256:db041887f1dc79cb6553d57012cac43e63567c0f4662671a6ef1b7d79bb1f28c /artifact/supervisor.tar /tmp/rc/supervisor.tar
COPY add_agents.sh fetch.py npm-agents.package.json npm-agents.package-lock.json npm-dsh.package.json npm-dsh.package-lock.json /tmp/rc/
RUN PIP_INDEX_URL=${AGENTS_PIP_INDEX_URL:-$PIP_INDEX_URL} PIP_DEFAULT_TIMEOUT=120 PIP_RETRIES=10 sh /tmp/rc/add_agents.sh && rm -rf /tmp/rc

# Runtime settings. No LD_LIBRARY_PATH: both engines load ROCm 7.2.1 from /opt/rocm through the system loader.
# AGENTS_SSH_PORT: the supervisor's sshd listens on 2222; the Agents side maps its Service port 22 to it.
# B0_APP/B0_PY: where the supervisor and /opt/b0/current/run.sh find Strata's server and its Python. The per-launch
# settings are not ENV here: the supervisor passes B0_MODEL, B0_HOST=127.0.0.1, B0_PORT and B0_LOG itself
# (Radeon-Cloud-Agents supervisor/model.py strata_launch). No STRATA_ALLOWED_HOSTS either, unlike images/strata-qwen38,
# which needs it because jupyter-server-proxy forwards the instance's public Host: here the only client is the
# supervisor's own loopback request, so the Host is the loopback literal the server already accepts (s-041, 12-02).
ENV PATH=/opt/agents/bin:${PATH} \
    AGENTS_SSH_PORT=2222 \
    B0_APP=/opt/strata/control B0_PY=/opt/strata/venv/bin/python STRATA_GGUF_PY=/opt/strata/gguf-py \
    HSA_DISABLE_COREDUMP_ON_EXCEPTION=1 \
    SHELL=/bin/bash
EXPOSE 2222
CMD ["/opt/agents/venv/bin/python", "-m", "radeon_agents.supervisor.main"]

# SSH sessions keep this image's environment: tools/release.py adds that step to every image (tools/keep_image_env.sh).
