#!/bin/sh
# Install Strata's y-stack engine for Qwen4-35B-A3B from /tmp/strata/strata.tgz (the bundle images/tf-strata uses: fork
# re6/y-ship 07c6775e8 + strata-numa d576080cc), laid out for the Agents supervisor as images/agents-qwen38-flash-next
# lays out its b0 bundle:
#   engine binaries: /opt/strata/build/strata and strata-numa;
#   engine server: /opt/strata/control with its own venv /opt/strata/venv (control/requirements.txt and
#     requirements-extra.txt, as images/tf-strata installs them);
#   the DFlash2 draft vocabulary: /opt/strata/data/df2-own135k-vocab.bin (checked against STRATA_DF2_VOCAB_SHA256);
#   the serving folder: /opt/b0/qwen4-y1 (run.sh, render.py, b0_serve.py, b0-qwen4.json.in from this image's folder, and
#     bin/ holding links to the engine binaries, so a copy of the folder still finds them), with /opt/b0/current
#     pointing at it.
# Everything is made readable and every directory searchable, owned by root, and the entry points executable.
# Last, it records the libraries the engine resolves now, before the Agents layer is installed:
# /opt/b0/libs.before has one line per library, "<soname> <resolved path> <sha256 of the file>". The Dockerfile's last
# build step and the smoke compare against it, so a later layer cannot change what strata loads without failing the build.
set -eu
: "${STRATA_TGZ_SHA256:?}" "${STRATA_DF2_VOCAB_SHA256:?}" "${STRATA_SERVING:?}"
cd /tmp/strata
echo "${STRATA_TGZ_SHA256}  strata.tgz" | sha256sum -c -
mkdir -p x && tar -xzf strata.tgz --no-same-owner -C x
echo "${STRATA_DF2_VOCAB_SHA256}  x/data/df2-own135k-vocab.bin" | sha256sum -c -
mkdir -p /opt/strata/build /opt/strata/data "/opt/b0/${STRATA_SERVING}/bin"
cp -a x/build/strata x/build/strata-numa /opt/strata/build/
cp -r x/control /opt/strata/control
install -m 0644 x/data/df2-own135k-vocab.bin /opt/strata/data/df2-own135k-vocab.bin
python3 -m venv /opt/strata/venv
/opt/strata/venv/bin/pip install --no-cache-dir -r /opt/strata/control/requirements.txt -r /tmp/rc/requirements-extra.txt
/opt/strata/venv/bin/pip check
/opt/strata/venv/bin/python -m compileall -q /opt/strata/control || true   # compiled once here, not at every start
for f in run.sh render.py b0_serve.py b0-qwen4.json.in; do cp "/tmp/rc/$f" "/opt/b0/${STRATA_SERVING}/$f"; done
ln -s /opt/strata/build/strata "/opt/b0/${STRATA_SERVING}/bin/strata"
ln -s /opt/strata/build/strata-numa "/opt/b0/${STRATA_SERVING}/bin/strata-numa"
ln -sfn "/opt/b0/${STRATA_SERVING}" /opt/b0/current
chown -R root:root /opt/strata /opt/b0
chmod -R a+rX,go-w /opt/strata /opt/b0
chmod 0755 /opt/b0/current/run.sh /opt/b0/current/b0_serve.py /opt/b0/current/render.py /opt/strata/build/strata \
    /opt/strata/build/strata-numa
# The template is whole JSON, names no card (render.py sets them) and has every placeholder render.py fills.
python3 - "/opt/b0/current/b0-qwen4.json.in" <<'PY'
import json, sys
text = open(sys.argv[1]).read()
for mark in ("@MODEL@", "@APP@", "@B0@", "@LOG@"):
    assert mark in text, mark
cfg = json.loads(text)
assert "gpu" not in cfg and "--max-context" in cfg["args"][:-1], "template"
print("b0-qwen4.json.in:", len(cfg["args"]), "engine arguments,", len(cfg["env"]), "settings")
PY
# The engine binary must find every ROCm library in this image. (`! cmd` would not stop `set -e`, hence the if.)
if ldd /opt/b0/current/bin/strata | grep "not found"; then echo "strata: unresolved libraries" >&2; exit 1; fi
ldd /opt/b0/current/bin/strata | awk '$2 == "=>" && $3 ~ /^\// {print $1, $3}' | while read -r name path; do
    echo "$name $(readlink -f "$path") $(sha256sum "$(readlink -f "$path")" | cut -d' ' -f1)"
done > /opt/b0/libs.before
grep -q '^libamdhip64.so.7 /opt/rocm' /opt/b0/libs.before || { cat /opt/b0/libs.before; echo "strata does not load ROCm from /opt/rocm" >&2; exit 1; }
cd / && rm -rf /tmp/strata
echo "add_strata.sh: engine installed, serving folder /opt/b0/${STRATA_SERVING}; libraries recorded in /opt/b0/libs.before:"
cat /opt/b0/libs.before
