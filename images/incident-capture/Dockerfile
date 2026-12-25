# incident-capture: rc-ops' GPU-fault capture image (gpu-kernwatch/incident_capture.sh, owner D-20261208-12) = the
# rocm/pytorch image the capture script already uses, plus a pinned py-spy for `py-spy dump --nonblocking --pid <pid>`
# (read-only stack dumps of the faulting process; never pauses it). Not a catalog image.
FROM docker.io/rocm/pytorch:rocm10.0_ubuntu26.04_py3.14_pytorch_release_2.13.0@sha256:8ccd7b7e5a313596a0d431f28fcc0a9e008629243bae3a05905db18d6e9ffccb

# py-spy 0.4.4, the official PyPI wheel (the binary lives in its .data/scripts). The wheel is fetched by hash from the
# build's pip index (pip --require-hashes), and the extracted binary is checked against its own sha256 before it is
# installed at a fixed path. Nothing from the wheel is run during the build.
ARG PIP_INDEX_URL
ARG PY_SPY_VERSION=0.4.4
ARG PY_SPY_WHEEL_SHA256=286a9ab113d255ffc10bf7e7fe2ae78c82d0dedb95259888e72935cdbd8f41d2
ARG PY_SPY_BIN_SHA256=a942634cb227b4e7104a2236462534c0ac4613e503f8a0e89a91e95ade0a7beb
RUN set -eux; d=$(mktemp -d); \
    echo "py-spy==${PY_SPY_VERSION} --hash=sha256:${PY_SPY_WHEEL_SHA256}" > "$d/req.txt"; \
    python3 -m pip download --no-deps --only-binary=:all: --platform manylinux1_x86_64 --python-version 3 \
        --implementation py --abi none --require-hashes -r "$d/req.txt" -d "$d"; \
    python3 -I -S -m zipfile -e "$d"/py_spy-${PY_SPY_VERSION}-*.whl "$d/x"; \
    echo "${PY_SPY_BIN_SHA256}  $d/x/py_spy-${PY_SPY_VERSION}.data/scripts/py-spy" | sha256sum -c -; \
    install -m 0755 "$d/x/py_spy-${PY_SPY_VERSION}.data/scripts/py-spy" /usr/local/bin/py-spy; \
    rm -rf "$d"
