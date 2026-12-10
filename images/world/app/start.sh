#!/bin/bash
# Container entry: hk's pinned GEMM decisions from the image (once), one copy per rank, then the world. The weights are
# the model store's version, mounted read-only at /models/ABot-World-0-5-5B-Iris. Nothing is downloaded; nothing is
# timed unless WM7_QKV=1 (one GEMM shape, below).
set -euo pipefail
export PATH=/opt/venv/bin:$PATH
DIT_RANKS=${DIT_RANKS:-4}
test -f /models/ABot-World-0-5-5B-Iris/diffusion_pytorch_model.safetensors
mkdir -p /cache/hk /cache/miopen /cache/triton /cache/hf

if [[ ! -e /cache/hk/.pinned ]]; then
  cp -r /opt/world-hk/. /cache/hk/
  touch /cache/hk/.pinned
fi
# wm7's fused q/k/v GEMM is a shape the image's decisions don't have: hk times it once, on the first DiT card.
if [[ ${WM7_QKV:-0} == 1 && ! -e /cache/hk/.pinned-qkv ]]; then
  HK_CACHE_DIR=/cache/hk python -m wm7.pin --min-m "${WM6_HK_MIN_M:-512}"
  touch /cache/hk/.pinned-qkv
fi
for r in $(seq 0 $((DIT_RANKS - 1))); do
  d=/cache/hk/rank$r
  [[ -d $d ]] && continue
  mkdir -p "$d"
  for f in /cache/hk/*; do [[ $(basename "$f") == rank* ]] || cp -r "$f" "$d"/; done
done

WORLD_DECODE_DEVICE=cuda:$DIT_RANKS exec torchrun --nproc-per-node "$DIT_RANKS" --master-port 29511 -m world_app.main
