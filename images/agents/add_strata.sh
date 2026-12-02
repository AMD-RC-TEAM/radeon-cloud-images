#!/bin/sh
# Install the Strata engine bundle (radeon-engine4's B0 serving bundle) from /tmp/strata/context.tgz, as
# images/strata-qwen38/add_strata.sh does, for a non-root runtime (Agents pods run as UID 1000):
#   engine server: /opt/strata/control with its own venv /opt/strata/venv (from the bundle's requirements.lock);
#   serving scripts and binaries: /opt/b0/<version>, with /opt/b0/current pointing at it.
# The bundle ships some directories and files as owner-only (bin/ is 0700), so everything is made readable and
# every directory searchable for all users, and the entry points executable.
# Last, it records the libraries the engine resolves now, before anything for vLLM is installed:
# /opt/b0/libs.before has one line per library, "<soname> <resolved path> <sha256 of the file>". add_vllm.sh and the
# smoke compare against it, so a later layer cannot change what strata loads without failing the build.
set -eu
: "${STRATA_BUNDLE_SHA256:?}" "${STRATA_BUNDLE_VERSION:?}"
cd /tmp/strata
echo "${STRATA_BUNDLE_SHA256}  context.tgz" | sha256sum -c -
mkdir -p ctx && tar -xzf context.tgz --no-same-owner -C ctx
test -d "ctx/b0/${STRATA_BUNDLE_VERSION}" || { echo "bundle has no b0/${STRATA_BUNDLE_VERSION}" >&2; exit 1; }
mkdir -p /opt/strata /opt/b0
cp -r ctx/control /opt/strata/control
cp -r "ctx/b0/${STRATA_BUNDLE_VERSION}" "/opt/b0/${STRATA_BUNDLE_VERSION}"
ln -sfn "/opt/b0/${STRATA_BUNDLE_VERSION}" /opt/b0/current
cp ctx/requirements.lock /opt/strata/requirements.lock
python3 -m venv /opt/strata/venv
/opt/strata/venv/bin/pip install --no-cache-dir -r /opt/strata/requirements.lock
/opt/strata/venv/bin/python -m compileall -q /opt/strata/control || true   # first start as UID 1000 cannot write .pyc
chown -R root:root /opt/strata /opt/b0
chmod -R a+rX /opt/strata /opt/b0
chmod 0755 /opt/b0/current/run.sh /opt/b0/current/b0_serve.py /opt/b0/current/render.py /opt/b0/current/bin/strata \
    /opt/b0/current/bin/strata-numa
# The engine binary must find every ROCm library in this image. (`! cmd` would not stop `set -e`, hence the if.)
if ldd /opt/b0/current/bin/strata | grep "not found"; then echo "strata: unresolved libraries" >&2; exit 1; fi
ldd /opt/b0/current/bin/strata | awk '$2 == "=>" && $3 ~ /^\// {print $1, $3}' | while read -r name path; do
    echo "$name $(readlink -f "$path") $(sha256sum "$(readlink -f "$path")" | cut -d' ' -f1)"
done > /opt/b0/libs.before
grep -q '^libamdhip64.so.7 /opt/rocm' /opt/b0/libs.before || { cat /opt/b0/libs.before; echo "strata does not load ROCm from /opt/rocm" >&2; exit 1; }
cd / && rm -rf /tmp/strata
echo "add_strata.sh: bundle ${STRATA_BUNDLE_VERSION} installed; libraries recorded in /opt/b0/libs.before:"
cat /opt/b0/libs.before
