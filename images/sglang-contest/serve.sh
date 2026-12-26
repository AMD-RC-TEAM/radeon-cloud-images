#!/bin/bash
set -eu
cd "$(dirname "$0")"
export PATH=/opt/venv/bin:/opt/rocm/bin:$PATH
export PYTHONPATH="$PWD:${PYTHONPATH:-}" RC_DATA=${RC_DATA:-/workspace}
export SGLANG_EXTERNAL_MODEL_PACKAGE=rcnative
export PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True
export OMP_NUM_THREADS=4
exec python -u launch.py --served-model-name qwen4 --host 127.0.0.1 --port 30000 --tp-size 1 --dtype bfloat16 \
 --max-running-requests 32 --max-total-tokens 131072 --context-length 131072 \
 --chunked-prefill-size 1024 --max-prefill-tokens 1024 --mem-fraction-static 0.93 \
 --disable-radix-cache --disable-overlap-schedule --disable-cuda-graph \
 --attention-backend triton --sampling-backend pytorch --watchdog-timeout 600 "$@"
