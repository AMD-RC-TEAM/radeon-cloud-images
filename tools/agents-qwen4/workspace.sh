#!/usr/bin/env bash
set -euo pipefail
export PATH=/opt/agents/bin:/opt/agents4/node24/bin:$PATH
if [[ ${AGENTS_MODE:-} != gpu || ${AGENTS_MODEL:-} != Qwen4-35B-A3B ]]; then
    exec /opt/agents4/workspace.sh
fi
cache=/opt/agents4-cache
test "$(cat "$cache/version")" = 98b164a4-e3fd1a1
test "$(stat -c %s "$cache/trunk.gguf")" = 24125226112
test "$(stat -c %s "$cache/trunk-pack/dense.bin")" = 809652736
test -s "$cache/trunk-pack/index.txt"
test -s "$cache/trunk-pack/tokenizer/vocab.json"
mkdir -p /tmp/rc
cd /tmp/rc
tar xzf /opt/agents4/engine.tgz
ln -s "$cache/trunk.gguf" trunk.gguf
ln -s "$cache/trunk-pack" trunk-pack
# Only use the link and template setup from the pinned bundle. Input checks and
# split.sh already ran in the node preparation job. Keep all code image-local.
sed -e 's|/weights/a1-85a51187|/weights/gguf|g' \
    -e '/^sha256sum -c - /,/^EOF$/d' -e '/^[(]cd .*sha256sum/d' \
    -e '/^bash split.sh$/d' prepare.sh >links.sh
bash links.sh
bash control.sh
export STRATA_DECODE_FIRST_MS=adaptive B0_HOST=127.0.0.1 HIP_MODE=sized OWN_PREFILL=1 CHUNK_CAP=4096
sed '/^exec .*candidate\/run.sh/d' candidate.sh >make-bundle.sh
bash make-bundle.sh
chmod +x candidate/run.sh
export AGENTS_STRATA_COMMAND=$PWD/candidate/run.sh
cd /workspace
exec /opt/agents/venv/bin/python -m radeon_agents.supervisor.main
