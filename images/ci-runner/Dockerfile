# ci-runner: the self-hosted GitHub Actions runner for this repository (radeon-images-runner*), with every tool its
# start script used to download at each start baked in and pinned, so the runner starts with no network access other
# than GitHub itself (A2-20261213-15: move the runners to nodes without general egress). Not a catalog image.
FROM ghcr.io/actions/actions-runner:2.337.0@sha256:e5496277be5d09bc968b3d64911b74e219ac4a3f2edce956a3ecf9271bea1ef4

USER root
# kubectl v1.31.5, crane v0.20.2 and the pip 24.3.1 wheel come from a pinned build input, not the internet: the cluster's egress (~24 KB/s)
# cuts a 56 MB download off (12-14). rc-artifacts/ci-runner-tools holds a tar of the two binaries and the pip wheel (pip = PyPI sha256 3790624780…); each is checked
# here against its published identity: kubectl = dl.k8s.io's kubectl.sha256 for v1.31.5, crane = the binary inside
# go-containerregistry_Linux_x86_64.tar.gz v0.20.2 (release checksum c14340087103ba9dadf61d45acd20675490fd0ccbd56ac7901fc1b502137f44b).
ARG KUBECTL_SHA256=fbecbfd375b3686002c2e81d51c390172f5ffba3d6b47920d55342cb03f557af
ARG CRANE_SHA256=7e00f53d871214a6eff6f67eef434745af6fd5e1c04fb563df37b93cc352f8c1
ARG PIP_WHEEL_SHA256=3790624780082365f47549d032f3770eeb2b1e8bd1f7b2e02dace1afa361b4ed
ARG CI_TOOLS_TAR_SHA256=13725a87c77fbac83b9f5abdb029b77680d6f217ad28a14320815d83c908c5df
COPY --from=rc-artifacts/ci-runner-tools@sha256:b515c483b749a639b49345d08d2b4f416af7dbfd7ba0feb7d7fcb0f37c04a9c6 /artifact/ci-tools.tar /tmp/ci-tools/ci-tools.tar
RUN set -eu; cd /tmp/ci-tools; \
    echo "${CI_TOOLS_TAR_SHA256}  ci-tools.tar" | sha256sum -c -; \
    tar -xf ci-tools.tar kubectl crane pip-24.3.1-py3-none-any.whl; \
    echo "${KUBECTL_SHA256}  kubectl" | sha256sum -c -; \
    echo "${CRANE_SHA256}  crane" | sha256sum -c -; \
    echo "${PIP_WHEEL_SHA256}  pip-24.3.1-py3-none-any.whl" | sha256sum -c -; \
    install -m 0755 kubectl crane /usr/local/bin/; \
    mkdir -p /tmp/ci && mv pip-24.3.1-py3-none-any.whl /tmp/ci/; \
    cd / && rm -rf /tmp/ci-tools

# The Python release.py and harbor.py need (PyYAML, requests), in a venv at /opt/ci-venv. The base has no ensurepip,
# so pip itself is the wheel from the tools tar (checked above) and runs from that file; every package is installed by hash
# from the build's pip index.
ARG PIP_INDEX_URL
COPY requirements.txt /tmp/ci/requirements.txt
RUN set -eu; \
    python3 -m venv --without-pip /opt/ci-venv; \
    /opt/ci-venv/bin/python3 /tmp/ci/pip-24.3.1-py3-none-any.whl/pip install --no-cache-dir --require-hashes \
      --only-binary=:all: -r /tmp/ci/requirements.txt; \
    rm -rf /tmp/ci

# The start script: copies the runner's registration from /state and runs it. No downloads.
COPY start.sh /usr/local/bin/ci-runner-start.sh
RUN chmod 0755 /usr/local/bin/ci-runner-start.sh
ENV PATH=/opt/ci-venv/bin:/usr/local/bin:$PATH
USER runner
# The image starts the runner itself; a deployment uses the image default (no command override). Rolling back means
# image and command together (the old image has no ci-runner-start.sh).
CMD ["/usr/local/bin/ci-runner-start.sh"]
