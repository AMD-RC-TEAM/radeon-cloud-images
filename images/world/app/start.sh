#!/bin/bash
# Container entry: hk's pinned GEMM decisions from the image (once), one copy per rank, then the world. The weights are
# the model store's version, mounted read-only at /models/ABot-World-0-5-5B-Iris; nothing is downloaded or timed here.
set -euo pipefail
export PATH=/opt/venv/bin:$PATH
DIT_RANKS=${DIT_RANKS:-4}
test -f /models/ABot-World-0-5-5B-Iris/diffusion_pytorch_model.safetensors
mkdir -p /cache/hk /cache/miopen /cache/triton /cache/hf

if [[ ! -e /cache/hk/.pinned ]]; then
  cp -r /opt/world-hk/. /cache/hk/
  touch /cache/hk/.pinned
fi
for r in $(seq 0 $((DIT_RANKS - 1))); do
  d=/cache/hk/rank$r
  [[ -d $d ]] && continue
  mkdir -p "$d"
  for f in /cache/hk/*; do [[ $(basename "$f") == rank* ]] || cp -r "$f" "$d"/; done
done

WORLD_DECODE_DEVICE=cuda:$DIT_RANKS exec torchrun --nproc-per-node "$DIT_RANKS" --master-port 29511 -m world_app.main
