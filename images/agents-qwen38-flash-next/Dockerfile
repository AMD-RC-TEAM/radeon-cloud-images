# Radeon Cloud Agents, the image for Qwen3.8-Flash-Next: Strata (our RDNA3 engine) with the model's prepared files, plus
# the same Agents layer as images/agents-cpu: the supervisor (the one server in an agent's pod) and the five agent
# harnesses at fixed versions (Claude Code, Codex, OpenCode, WorkBuddy Code, DeepSeek Harness). One image per model (Radeon-Cloud-Agents
# issue #8): an Agents release names this image under the key `qwen38-flash-next` and images/agents-cpu under `cpu`.
# It replaces images/agents, which also held vLLM for Qwen3-14B; that model and vLLM are gone from Agents.
# Not a notebook image: Agents pods run this image's command (the supervisor), or
# `python -m radeon_agents.supervisor.strata_serve` to serve the model only. No JupyterLab.
# The default user is root, as in RCI's notebook images (owner decision 12-02, PR #79 review): Agents pods run as root
# with allowPrivilegeEscalation false and every capability dropped except the few the pod adds for sshd and the tools
# (today CHOWN, DAC_OVERRIDE, FOWNER, FSETID, SETGID, SETUID, KILL, NET_BIND_SERVICE, SYS_CHROOT; Radeon-Cloud-Agents
# deploy/direct/render.py). So there is no USER line and no extra user.
#
# Owner decision (12-02): the base is Strata's own, the public ROCm 7.2.1 dev image on Ubuntu 24.04, exactly as in
# images/strata-qwen38. The engine is built and measured against ROCm 7.2.1 and needs glibc 2.38. The Agents layer goes
# on top, and the build checks that it leaves Strata's libraries untouched (step 3).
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

# 1. System packages from the Ubuntu archive only (add_packages.sh) and the SSH server (add_openssh.sh). Done before
#    strata records the libraries it loads, so the check that the Agents layer changes none of them stays exact.
#    add_packages.sh, add_openssh.sh, add_agents.sh, fetch.py and the npm-* files are the same files as in
#    images/agents-cpu (tools/release.py sends one image folder as the build context, so they cannot be shared);
#    tools/check_agents_shared.py fails the PR check when the two copies differ.
#    e2fsprogs: the pod's init container formats the agent's temporary disk (mkfs.ext4), as in RCI's notebook pods.
COPY add_packages.sh add_openssh.sh /tmp/rc/
RUN sh /tmp/rc/add_packages.sh python3-venv git ripgrep xz-utils ca-certificates curl e2fsprogs && \
    sh /tmp/rc/add_openssh.sh && \
    rm -rf /tmp/rc

# 2. Strata first. The engine bundle (scripts + engine binaries) comes from a small sha-pinned image in our Harbor, not
#    from git; the sha is checked again in add_strata.sh. Bundle b0-1x-v3.6.2 (fork tag b0-1x-v3.6.2, the production
#    bundle on 12-01); its serving folder is b0/v3.6. Written without a registry, like FROM: tools/release.py points
#    `rc-artifacts/...` at our Harbor at build time (repo README: "Build inputs from Harbor").
#    add_strata.sh records the libraries the engine resolves in /opt/b0/libs.before, before the Agents layer.
ARG STRATA_BUNDLE_VERSION=v3.6
ARG STRATA_BUNDLE_SHA256=92e7fc9fee5a4c17b4bbc008d90de6341713d0d980e24e2f222c38d05a39911e
COPY --from=rc-artifacts/strata-bundle@sha256:3c50a25796a2b203bd7f9d9cc8ce899cfc90b9b4342c9129f716673edaf87233 /bundle/context.tgz /tmp/strata/context.tgz
COPY add_strata.sh /tmp/rc/add_strata.sh
RUN PIP_INDEX_URL=${AGENTS_PIP_INDEX_URL:-$PIP_INDEX_URL} PIP_DEFAULT_TIMEOUT=120 PIP_RETRIES=10 sh /tmp/rc/add_strata.sh && rm -rf /tmp/rc
#    Qwen3.8-Flash-Next's files that strata serves from beside the GGUF, one sha-pinned Harbor build input (owner decision
#    12-03): the pack and the MTP draft layer made from the model once, and the small files that are in neither the bundle
#    nor the GGUF (expert-profile.bin: which experts start resident; draft-vocab.bin, hipblaslt-tuning.txt). 16 files,
#    2.4 GB, equal to production's SHA256SUMS of 11-29 file by file; built on wx-k8s-prod-s-041 on 12-02 with this
#    bundle's tools and pushed from there on 12-03. They are the same on every machine, so no machine builds them (before,
#    each node did, which needed memory held back on every node). gguf.txt lists the GGUF shards they were made from
#    (sha256, size, name): the Agents supervisor serves the model only from a copy whose names and sizes match it.
#    The checks: the two lists are the pinned ones, every file matches SHA256SUMS, and nothing else is in the folder.
ARG STRATA_FILES_SUMS_SHA256=8f9241481798a40daf4e31798f5748795610ad5da852c782fc11b39e3daea361
ARG STRATA_FILES_GGUF_SHA256=41c8d0d2c252370ea5e49306a9459d26f2c53526a592cf2ca4450a40e0984f25
COPY --from=rc-artifacts/strata-model-files@sha256:00cf1146d3fab63c064b8fb72d94ce36fac81df0a0beb2c212a60f8044c23908 /artifact/ /opt/strata/models/qwen38-flash-next/
RUN cd /opt/strata/models/qwen38-flash-next && printf '%s\n' \
      "${STRATA_FILES_SUMS_SHA256}  SHA256SUMS" "${STRATA_FILES_GGUF_SHA256}  gguf.txt" | sha256sum -c - && \
    sha256sum -c SHA256SUMS && \
    test "$(find . -type f | wc -l)" = "$(( $(wc -l < SHA256SUMS) + 2 ))" && test "$(wc -l < gguf.txt)" = 2
#    llama.cpp's gguf-py at the commit the bundle's setup.py pins (LLAMA_CPP_COMMIT): the bundle's tools that make the
#    files above (iq_pack.py, mtp_pack.py, mtp_rt.py) read GGUF with it, so they can be made again for a new bundle, and only this gguf-py knows Q2_0 (type 42). Pure Python; its packages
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
# 3. The harnesses and the supervisor (add_agents.sh). Versions as Radeon-Cloud-Agents deploy/direct/render.py VERSIONS.
#    The supervisor artifact is built in Radeon-Cloud-Agents (deploy/artifact/build.py: src/radeon_agents, web/ and the
#    Python lock of one commit, as one tar with a fixed sha256) and pushed to Harbor as rc-artifacts/agents-supervisor.
#    Current: agents-supervisor:0.1.0-656926e (Radeon-Cloud-Agents commit 656926e). To update, rebuild the artifact from the
#    new commit, push it the same way, and change the digest and SUPERVISOR_SHA256 together.
ARG CLAUDE_VERSION=2.1.336
ARG CODEX_VERSION=0.174.0
ARG OPENCODE_VERSION=1.19.6
# WorkBuddy uses the matching read-only supervisor package mounted by the
# Agents deployment. The base artifact remains the default for other agents.
ARG CODEBUDDY_VERSION=2.191.3
ARG DSH_VERSION=0.2.2-rc.5
ARG NODE_VERSION=24.11.1
ARG NODE_SHA256=60e3b0a8500819514aca603487c254298cd776de0698d3cd08f11dba5b8289a8
ARG NODE_MIRROR=https://npmmirror.com/mirrors/node
ARG NPM_REGISTRY=https://registry.npmmirror.com
ARG SUPERVISOR_SHA256=fca97b0d1b9f8e4004693259183e8e92d85c159a855be8fedc0c41eb75ef0a08
COPY --from=rc-artifacts/agents-supervisor@sha256:7f379cc217d0bfd01f1c55ffa7160190175266391096d421afb4cf4420f8b41d /artifact/supervisor.tar /tmp/rc/supervisor.tar
COPY add_agents.sh fetch.py npm-agents.package.json npm-agents.package-lock.json npm-dsh.package.json npm-dsh.package-lock.json npm-workbuddy.package.json npm-workbuddy.package-lock.json /tmp/rc/
RUN PIP_INDEX_URL=${AGENTS_PIP_INDEX_URL:-$PIP_INDEX_URL} PIP_DEFAULT_TIMEOUT=120 PIP_RETRIES=10 sh /tmp/rc/add_agents.sh && rm -rf /tmp/rc
#    strata is unchanged by the Agents layer: the same libraries, the same files as add_strata.sh recorded.
RUN ldd /opt/b0/current/bin/strata | awk '$2 == "=>" && $3 ~ /^\// {print $1, $3}' | while read -r name path; do \
      echo "$name $(readlink -f "$path") $(sha256sum "$(readlink -f "$path")" | cut -d' ' -f1)"; done > /tmp/libs.after && \
    diff /opt/b0/libs.before /tmp/libs.after && rm -f /tmp/libs.after && \
    echo "strata's libraries unchanged ($(wc -l < /opt/b0/libs.before) libraries, paths and sha256)"

# Runtime settings. No LD_LIBRARY_PATH: the engine loads ROCm 7.2.1 from /opt/rocm through the system loader.
# AGENTS_SSH_PORT: the supervisor's sshd listens on 2222; the Agents side maps its Service port 22 to it.
# B0_APP/B0_PY: where the supervisor and /opt/b0/current/run.sh find Strata's server and its Python. The per-launch
# settings are not ENV here: the supervisor passes B0_MODEL, B0_HOST, B0_PORT and B0_LOG itself, and starts run.sh from
# its own copy of /opt/b0/current with the slots and context of the Agents catalog written in
# (Radeon-Cloud-Agents supervisor/strata_serve.py; /opt/b0 itself is never changed). No STRATA_ALLOWED_HOSTS, unlike
# images/strata-qwen38, which needs it because jupyter-server-proxy forwards the instance's public Host. Strata is
# always called by its loopback address here: in an agent's pod by the supervisor's own endpoint, and in a model pod
# (strata_serve, which CPU agents call over the network) by the gate in front of it, which listens on the pod's port,
# passes on only the inference routes and calls Strata at 127.0.0.1 (Radeon-Cloud-Agents supervisor/model_gate.py,
# from 0.1.0-503dae6; s-041, 12-08).
ENV PATH=/opt/agents/bin:${PATH} \
    AGENTS_SSH_PORT=2222 \
    B0_APP=/opt/strata/control B0_PY=/opt/strata/venv/bin/python STRATA_GGUF_PY=/opt/strata/gguf-py \
    HSA_DISABLE_COREDUMP_ON_EXCEPTION=1 \
    SHELL=/bin/bash
EXPOSE 2222
CMD ["/opt/agents/venv/bin/python", "-m", "radeon_agents.supervisor.main"]

# SSH sessions keep this image's environment: tools/release.py adds that step to every image (tools/keep_image_env.sh).
