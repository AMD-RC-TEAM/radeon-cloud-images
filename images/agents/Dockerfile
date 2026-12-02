# Radeon Cloud Agents: the workspace image of one Agents release. It holds the supervisor (the one server in an agent's
# pod), the four agent harnesses at fixed versions (Claude Code, Codex, OpenCode, DeepSeek Harness) and both model
# servers: Strata (our RDNA3 engine) and vLLM. One image = one release (Radeon-Cloud-Agents docs/target-architecture.md,
# section 5). Not a notebook image: Agents pods run this image's command (the supervisor), as UID 1000, all
# capabilities dropped. No JupyterLab.
#
# Owner decision (12-02): the base is Strata's own, the public ROCm 7.2.1 dev image on Ubuntu 24.04, exactly as in
# images/strata-qwen38. The engine is built and measured against ROCm 7.2.1 and needs glibc 2.38, so it cannot run on
# the vLLM image (Ubuntu 22.04, glibc 2.35, ROCm 7.2.3). vLLM goes on top in its own venv, from vLLM's prebuilt
# ROCm 7.2 wheels, and the build checks that it leaves Strata's libraries untouched (add_vllm.sh).
FROM docker.io/rocm/dev-ubuntu-24.04:7.2.1-complete@sha256:3db551c4e1229aac1857ac44fcb6141bb749f41348eb572452f11279153c13c3

ARG APT_MIRROR=mirrors.aliyun.com
# The build sets this to a PyPI mirror reachable from the build cluster; it is not kept in the image.
ARG PIP_INDEX_URL

# 1. System packages from the Ubuntu archive only (add_packages.sh), the SSH server (add_openssh.sh), and the user the
#    pods run as: UID/GID 1000 `agent`, home /home/agent (writable), in the video and render groups. The base's
#    `ubuntu` user holds UID 1000, so it is renamed. python3-dev: Triton compiles its small launcher with Python.h.
COPY add_packages.sh add_openssh.sh /tmp/rc/
RUN sh /tmp/rc/add_packages.sh python3-venv python3-dev git ripgrep xz-utils ca-certificates curl && \
    sh /tmp/rc/add_openssh.sh && \
    if getent passwd 1000 >/dev/null; then \
        old=$(getent passwd 1000 | cut -d: -f1); \
        usermod -l agent -d /home/agent -m -s /bin/bash "$old" && groupmod -n agent "$(id -gn agent)"; \
    else \
        groupadd -g 1000 agent && useradd -u 1000 -g 1000 -m -d /home/agent -s /bin/bash agent; \
    fi && \
    usermod -aG video,render agent && test "$(id -u agent):$(id -g agent)" = "1000:1000" && \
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
RUN sh /tmp/rc/add_strata.sh && rm -rf /tmp/rc

# 3. vLLM 0.33.0 in its own venv /opt/vllm (add_vllm.sh): vLLM's ROCm 7.2 wheels (vllm-wheels.txt, sha256-checked) and
#    its pinned PyPI dependencies (requirements-vllm.txt), all --no-deps; the RDNA3 attention default of images/vllm.
#    Set VLLM_WHEELS_MIRROR to a copy of the wheel folder if wheels.vllm.ai is slow or unreachable from the build cluster.
ARG VLLM_WHEELS_MIRROR=
COPY add_packages.sh add_vllm.sh fetch.py vllm-wheels.txt requirements-vllm.txt rc_vllm_defaults.py rc_vllm_defaults.pth /tmp/rc/
RUN sh /tmp/rc/add_vllm.sh && rm -rf /tmp/rc

# 4. The harnesses and the supervisor (add_agents.sh). Versions as Radeon-Cloud-Agents deploy/direct/render.py VERSIONS.
#    The supervisor artifact is built in Radeon-Cloud-Agents (deploy/artifact/build.py: src/radeon_agents, web/ and the
#    Python lock of one commit, as one tar with a fixed sha256) and pushed to Harbor as rc-artifacts/agents-supervisor.
#    Current: agents-supervisor:0.1.0-d8ca7eb (Radeon-Cloud-Agents commit d8ca7eb). To update, rebuild the artifact from the
#    new commit, push it the same way, and change the digest and SUPERVISOR_SHA256 together.
ARG CLAUDE_VERSION=2.1.329
ARG CODEX_VERSION=0.171.0
ARG OPENCODE_VERSION=1.19.6
ARG DSH_VERSION=0.2.2-rc.5
ARG NODE_VERSION=24.11.1
ARG NODE_SHA256=60e3b0a8500819514aca603487c254298cd776de0698d3cd08f11dba5b8289a8
ARG NODE_MIRROR=https://npmmirror.com/mirrors/node
ARG NPM_REGISTRY=https://registry.npmmirror.com
ARG SUPERVISOR_SHA256=3a29eb72868ff648dc05048fd0c4233924320cf4e37cc7285078ca7152a2730b
COPY --from=rc-artifacts/agents-supervisor@sha256:d7c82765bef08d75098b8f29781d8d9e728c6ccc2a4b89812aa406670e32ebbf /artifact/supervisor.tar /tmp/rc/supervisor.tar
COPY add_agents.sh fetch.py /tmp/rc/
RUN sh /tmp/rc/add_agents.sh && rm -rf /tmp/rc

# Runtime settings. No LD_LIBRARY_PATH: both engines load ROCm 7.2.1 from /opt/rocm through the system loader.
# AGENTS_SSH_PORT: the supervisor's sshd runs as UID 1000 without capabilities, so it cannot bind port 22.
# B0_*: where the supervisor and /opt/b0/current/run.sh find Strata's server and its Python.
ENV PATH=/opt/agents/bin:${PATH} \
    AGENTS_SSH_PORT=2222 \
    B0_APP=/opt/strata/control B0_PY=/opt/strata/venv/bin/python \
    HSA_DISABLE_COREDUMP_ON_EXCEPTION=1 \
    SHELL=/bin/bash
EXPOSE 2222
CMD ["/opt/agents/venv/bin/python", "-m", "radeon_agents.supervisor.main"]

# SSH sessions keep this image's environment: tools/release.py adds that step to every image (tools/keep_image_env.sh).
