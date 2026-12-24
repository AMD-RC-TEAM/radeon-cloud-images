#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
export PATH=/opt/venv/bin:/opt/rocm/bin:$PATH
export PYTHONPATH="$PWD${PYTHONPATH:+:$PYTHONPATH}"
export LD_LIBRARY_PATH="$PWD/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export RC_DATA=${RC_DATA:-/workspace}
export SGLANG_EXTERNAL_MODEL_PACKAGE=rcq4
export RC_CTX=${RC_CTX:-131072} RC_SEQS=${RC_SEQS:-32} RC_CHUNK=${RC_CHUNK:-1024}
export RC_GGUF=${RC_GGUF:-$RC_DATA/gguf/UD-Q4_K_M/Qwen4-35B-A3B-UD-Q4_K_M-00001-of-00002.gguf}
test -f "$RC_GGUF"
export RC_TOKEN=${RC_TOKEN:-$RC_DATA/token/tokenizer-compat}
export RC_MODEL=$(mktemp -d)
python prepare.py
scheduler=(--disable-overlap-schedule)
if [[ ${RC_OVERLAP:-0} == 1 ]]; then scheduler=(); fi
exec python -m sglang.launch_server --model-path "$RC_MODEL" --served-model-name qwen4 \
 --host "${RC_HOST:-127.0.0.1}" --port "${RC_PORT:-30000}" --tp-size 1 \
 --max-running-requests "$RC_SEQS" --max-total-tokens "$RC_CTX" --context-length "$RC_CTX" \
 --chunked-prefill-size "$RC_CHUNK" --max-prefill-tokens "$RC_CHUNK" \
 --disable-radix-cache "${scheduler[@]}" --disable-cuda-graph \
 --attention-backend triton --sampling-backend pytorch --watchdog-timeout 600 "$@"
