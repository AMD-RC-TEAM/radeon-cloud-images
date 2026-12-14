# ci-runner: the self-hosted GitHub Actions runner for this repository (radeon-images-runner*), with every tool its
# start script used to download at each start baked in and pinned, so the runner starts with no network access other
# than GitHub itself (A2-20261213-15: move the runners to nodes without general egress). Not a catalog image.
FROM ghcr.io/actions/actions-runner:2.337.0@sha256:e5496277be5d09bc968b3d64911b74e219ac4a3f2edce956a3ecf9271bea1ef4

USER root
# kubectl v1.31.5 and crane v0.20.2 come from a pinned build input, not the internet: the cluster's egress (~24 KB/s)
# cuts a 56 MB download off (12-14). rc-artifacts/ci-runner-tools holds a tar of the two binaries; each is checked
# here against its published identity: kubectl = dl.k8s.io's kubectl.sha256 for v1.31.5, crane = the binary inside
# go-containerregistry_Linux_x86_64.tar.gz v0.20.2 (release checksum c14340087103ba9dadf61d45acd20675490fd0ccbd56ac7901fc1b502137f44b).
ARG KUBECTL_SHA256=fbecbfd375b3686002c2e81d51c390172f5ffba3d6b47920d55342cb03f557af
ARG CRANE_SHA256=7e00f53d871214a6eff6f67eef434745af6fd5e1c04fb563df37b93cc352f8c1
ARG CI_TOOLS_TAR_SHA256=e48ee6df29f2c8cdec42973453d4830eecda81c8a3057441ec5cfd615098db23
COPY --from=rc-artifacts/ci-runner-tools@sha256:089ff806b4252a9e0ae2d3cd152b42f0ef95c9739567c33c95c212ed096f737a /artifact/ci-tools.tar /tmp/ci-tools/ci-tools.tar
RUN set -eu; cd /tmp/ci-tools; \
    echo "${CI_TOOLS_TAR_SHA256}  ci-tools.tar" | sha256sum -c -; \
    tar -xf ci-tools.tar kubectl crane; \
    echo "${KUBECTL_SHA256}  kubectl" | sha256sum -c -; \
    echo "${CRANE_SHA256}  crane" | sha256sum -c -; \
    install -m 0755 kubectl crane /usr/local/bin/; \
    cd / && rm -rf /tmp/ci-tools

# The Python release.py and harbor.py need (PyYAML, requests), in a venv at /opt/ci-venv. The base has no ensurepip,
# so pip itself comes as a wheel pinned by sha256 and runs from that file; every package is installed by hash.
ARG PIP_INDEX_URL
ARG PIP_WHEEL_URL=https://files.pythonhosted.org/packages/ef/7d/500c9ad20238fcfcb4cb9243eede163594d7020ce87bd9610c9e02771876/pip-24.3.1-py3-none-any.whl
ARG PIP_WHEEL_SHA256=3790624780082365f47549d032f3770eeb2b1e8bd1f7b2e02dace1afa361b4ed
COPY requirements.txt /tmp/ci/requirements.txt
RUN set -eu; \
    curl -fsSL --retry 3 --max-time 900 -o /tmp/ci/pip-24.3.1-py3-none-any.whl "${PIP_WHEEL_URL}"; \
    echo "${PIP_WHEEL_SHA256}  /tmp/ci/pip-24.3.1-py3-none-any.whl" | sha256sum -c -; \
    python3 -m venv --without-pip /opt/ci-venv; \
    /opt/ci-venv/bin/python3 /tmp/ci/pip-24.3.1-py3-none-any.whl/pip install --no-cache-dir --require-hashes \
      --only-binary=:all: -r /tmp/ci/requirements.txt; \
    rm -rf /tmp/ci

# The start script: copies the runner's registration from /state and runs it. No downloads.
COPY start.sh /usr/local/bin/ci-runner-start.sh
RUN chmod 0755 /usr/local/bin/ci-runner-start.sh
ENV PATH=/opt/ci-venv/bin:/usr/local/bin:$PATH
USER runner
