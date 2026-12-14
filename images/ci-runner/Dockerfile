# ci-runner: the self-hosted GitHub Actions runner for this repository (radeon-images-runner*), with every tool its
# start script used to download at each start baked in and pinned, so the runner starts with no network access other
# than GitHub itself (A2-20261213-15: move the runners to nodes without general egress). Not a catalog image.
FROM ghcr.io/actions/actions-runner:2.337.0@sha256:e5496277be5d09bc968b3d64911b74e219ac4a3f2edce956a3ecf9271bea1ef4

USER root
# kubectl and crane, pinned by sha256 (dl.k8s.io / GitHub release checksums), with the daocloud mirror as fallback.
ARG KUBECTL_VERSION=v1.31.5
ARG KUBECTL_SHA256=fbecbfd375b3686002c2e81d51c390172f5ffba3d6b47920d55342cb03f557af
ARG CRANE_VERSION=v0.20.2
ARG CRANE_TGZ_SHA256=c14340087103ba9dadf61d45acd20675490fd0ccbd56ac7901fc1b502137f44b
RUN set -eu; d=$(mktemp -d); \
    for base in https://dl.k8s.io https://files.m.daocloud.io/dl.k8s.io; do \
      curl -fsSL --retry 3 --max-time 600 -o "$d/kubectl" "$base/release/${KUBECTL_VERSION}/bin/linux/amd64/kubectl" && break; done; \
    echo "${KUBECTL_SHA256}  $d/kubectl" | sha256sum -c -; \
    install -m 0755 "$d/kubectl" /usr/local/bin/kubectl; \
    for base in https://github.com https://files.m.daocloud.io/github.com; do \
      curl -fsSL --retry 3 --max-time 600 -o "$d/crane.tgz" \
        "$base/google/go-containerregistry/releases/download/${CRANE_VERSION}/go-containerregistry_Linux_x86_64.tar.gz" && break; done; \
    echo "${CRANE_TGZ_SHA256}  $d/crane.tgz" | sha256sum -c -; \
    tar -xzf "$d/crane.tgz" -C "$d" crane; install -m 0755 "$d/crane" /usr/local/bin/crane; \
    rm -rf "$d"

# The Python release.py and harbor.py need (PyYAML, requests), in a venv at /opt/ci-venv. The base has no ensurepip,
# so pip itself comes as a wheel pinned by sha256 and runs from that file; every package is installed by hash.
ARG PIP_INDEX_URL
ARG PIP_WHEEL_URL=https://files.pythonhosted.org/packages/ef/7d/500c9ad20238fcfcb4cb9243eede163594d7020ce87bd9610c9e02771876/pip-24.3.1-py3-none-any.whl
ARG PIP_WHEEL_SHA256=3790624780082365f47549d032f3770eeb2b1e8bd1f7b2e02dace1afa361b4ed
COPY requirements.txt /tmp/ci/requirements.txt
RUN set -eu; \
    curl -fsSL --retry 3 -o /tmp/ci/pip-24.3.1-py3-none-any.whl "${PIP_WHEEL_URL}"; \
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
