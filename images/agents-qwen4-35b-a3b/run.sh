#!/bin/bash
# run.sh: start Qwen4-35B-A3B on Strata (one engine per visible W7900D card behind one OpenAI-compatible server), the same
# contract as the b0-1x-v3.6 bundle's run.sh that images/agents-qwen38-flash-next carries, so the Agents supervisor starts
# either one the same way (Radeon-Cloud-Agents supervisor/strata_serve.py).
# Env: B0_MODEL (model dir: gguf/ plus the files under /opt/strata/models/qwen4-35b-a3b, as the supervisor links them),
#      B0_APP (Strata control dir), B0_LOG (log dir), B0_HOST (0.0.0.0), B0_PORT (8080), B0_PY (python with the server's
#      deps), B0_NUMA_CPUS (split|node), B0_CARDS (default: visible GPUs = ROCR_VISIBLE_DEVICES count, else all KFD GPUs).
# The server is the engine's serve/server.py via b0_serve.py (adds an eager restart of dead replicas).
# Stop with SIGTERM only (the server stops the engines; SIGKILL can leak VRAM).
set -eu
B0=$(cd "$(dirname "$0")" && pwd)
: "${B0_MODEL:?}" "${B0_APP:?}"; LOG=${B0_LOG:-$B0/logs}; mkdir -p "$LOG"
if [ -z "${B0_CARDS:-}" ]; then
  if [ -n "${ROCR_VISIBLE_DEVICES:-}" ]; then B0_CARDS=$(echo "$ROCR_VISIBLE_DEVICES" | tr ',' '\n' | grep -c .)
  else B0_CARDS=$(grep -ls "^simd_count [1-9]" /sys/class/kfd/kfd/topology/nodes/*/properties 2>/dev/null | wc -l); fi
fi
for f in gguf/Qwen4-35B-A3B-Q8_0.gguf pack/index.txt pack/tokenizer/vocab.json mtp-rt/experts.bin expert-profile-40x256.bin \
         df2-q8_0.pack; do
  [ -e "$B0_MODEL/$f" ] || { echo "run.sh: missing $B0_MODEL/$f" >&2; exit 2; }; done
python3 "$B0/render.py" "$B0/b0-qwen4.json.in" "$LOG/config.json" --model "$B0_MODEL" --app "$B0_APP" --b0 "$B0" \
  --log "$LOG" --cards "$B0_CARDS" --host "${B0_HOST:-0.0.0.0}" --port "${B0_PORT:-8080}" --numa-cpus "${B0_NUMA_CPUS:-}"
export HSA_DISABLE_COREDUMP_ON_EXCEPTION=1; ulimit -c 0
PY=${B0_PY:-}
for c in "$B0_APP/../.venv/bin/python" "$B0_APP/.venv/bin/python"; do [ -z "$PY" ] && [ -x "$c" ] && PY=$c; done
PY=${PY:-python3}
cd "$B0_APP"
exec "$PY" -s "$B0/b0_serve.py" --engine strata --config "$LOG/config.json" --host "${B0_HOST:-0.0.0.0}" --port "${B0_PORT:-8080}"
