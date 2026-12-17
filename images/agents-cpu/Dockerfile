# Radeon Cloud Agents, the image for agent pods that run no model (Radeon-Cloud-Agents issue #8): the supervisor (the
# one server in an agent's pod), the five agent harnesses at fixed versions (Claude Code, Codex, OpenCode, WorkBuddy Code, DeepSeek
# Harness), the SSH server and the tools an agent's shell needs. No ROCm, no Strata, no vLLM and no model files: the
# model is served elsewhere (a hosted API, or a model service in its own pod from images/agents-qwen38-flash-next).
# An Agents release names this image under the key `cpu` and one image per model under the model's key.
# Not a notebook image: Agents pods run this image's command (the supervisor). No JupyterLab.
# The default user is root, as in RCI's notebook images and images/agents-qwen38-flash-next (owner decision 12-02): Agents
# pods run as root with allowPrivilegeEscalation false and every capability dropped except the few the pod adds for sshd
# and the tools (Radeon-Cloud-Agents deploy/direct/render.py). So there is no USER line and no extra user.
#
# Base: the official Ubuntu 24.04 image, pinned by the digest of its linux/amd64 manifest as images/nginx pins its
# Docker Hub base (a non-GPU image needs no ROCm base). Ubuntu 24.04 because the supervisor's Python lock is made for
# its Python 3.12, the same as in images/agents-qwen38-flash-next. This is noble-20261120.1 (pushed 12-03).
FROM docker.io/library/ubuntu:24.04@sha256:b7521181b30c566b297c6b60a0a59124213353c05552c67c76285ffef2866486

# Mirrors, as measured for images/agents-qwen38-flash-next (see there): Huawei Cloud for Ubuntu and PyPI.
ARG APT_MIRROR=mirrors.huaweicloud.com
# The build passes PIP_INDEX_URL (tools/release.py); this image's pip step uses AGENTS_PIP_INDEX_URL. Set it empty to
# use the build's own index instead; the step never leaves pip without an index, because pypi.org is not reachable from
# the build cluster.
ARG PIP_INDEX_URL
ARG AGENTS_PIP_INDEX_URL=https://repo.huaweicloud.com/repository/pypi/simple/

# 1. System packages from the Ubuntu archive (add_packages.sh) and the SSH server (add_openssh.sh).
#    For the build and the supervisor: python3, python3-venv, ca-certificates, xz-utils, curl, git, ripgrep (the same
#    set images/agents-qwen38-flash-next adds to its ROCm base, which already has Python).
#    For an agent's shell (the bare Ubuntu image has almost nothing): python3-pip, make, gcc, g++, wget, unzip, zip, jq,
#    less, nano, procps, file. e2fsprogs: the pod's init container formats the agent's temporary disk (mkfs.ext4), as in
#    RCI's notebook pods. A modest set: anything else an agent can install itself (it is root). apt keeps the
#    image's archive.ubuntu.com / security.ubuntu.com sources (APT_MIRROR is a build arg and changes only the build's
#    copy) and reaches them through the agent pod's HTTP proxy, the site's notebook egress proxy, whose allowlist has
#    .ubuntu.com (RC-2, 12-08 09:31Z: apt-get update 34 s, install 4 s; .mirrors.huaweicloud.com is also allowed, 3 s).
#    add_packages.sh, add_openssh.sh, add_agents.sh, fetch.py and the npm-* files are the same files as in
#    images/agents-qwen38-flash-next (tools/release.py sends one image folder as the build context, so they cannot be
#    shared); tools/check_agents_shared.py fails the PR check when the two copies differ.
COPY add_packages.sh add_openssh.sh /tmp/rc/
RUN sh /tmp/rc/add_packages.sh python3 python3-venv python3-pip ca-certificates xz-utils curl git ripgrep \
      make gcc g++ wget unzip zip jq less nano procps file e2fsprogs && \
    sh /tmp/rc/add_openssh.sh && \
    rm -rf /tmp/rc

# 2. The harnesses and the supervisor (add_agents.sh). Versions as Radeon-Cloud-Agents deploy/direct/render.py VERSIONS,
#    and the same lines as in images/agents-qwen38-flash-next: one Agents release uses both images, so the harness
#    versions and the supervisor artifact must be the same in both (tools/check_agents_shared.py checks these lines too).
#    The supervisor artifact is built in Radeon-Cloud-Agents (deploy/artifact/build.py: src/radeon_agents, web/ and the
#    Python lock of one commit, as one tar with a fixed sha256) and pushed to Harbor as rc-artifacts/agents-supervisor.
#    Current: agents-supervisor:0.1.0-656926e (Radeon-Cloud-Agents commit 656926e). To update, rebuild the artifact from the
#    new commit, push it the same way, and change the digest and SUPERVISOR_SHA256 together.
#    pip: PIP_DEFAULT_TIMEOUT/PIP_RETRIES for this build only (not ENV): the PyPI mirror stalled for more than pip's
#    15 s on 12-02.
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

# Runtime settings. AGENTS_SSH_PORT: the supervisor's sshd listens on 2222; the Agents side maps its Service port 22 to it.
ENV PATH=/opt/agents/bin:${PATH} \
    AGENTS_SSH_PORT=2222 \
    SHELL=/bin/bash
EXPOSE 2222
CMD ["/opt/agents/venv/bin/python", "-m", "radeon_agents.supervisor.main"]

# SSH sessions keep this image's environment: tools/release.py adds that step to every image (tools/keep_image_env.sh).
