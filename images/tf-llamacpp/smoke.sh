#!/bin/bash
# tf-llamacpp: llama-server built for gfx1100 starts through tf-serve on a small public GGUF (the real model is mounted
# in production), answers /health, lists the alias in /v1/models, serves one chat completion and exposes /metrics.
set -euo pipefail
grep -m1 -E 'gfx1100' <<<"$(rocminfo)"
echo "llama.cpp $(cat /opt/llama.cpp/COMMIT)"; llama-server --version > /tmp/version.txt 2>&1 || true; head -2 /tmp/version.txt
G=/hf-cache/tf-llamacpp/qwen2.5-0.5b-instruct-q4_k_m.gguf
for i in 1 2 3; do [ -s "$G" ] && break; mkdir -p "$(dirname "$G")"
  timeout 600 python3 -c 'import shutil,sys; from urllib.request import urlopen
u=sys.argv[2]+"/Qwen/Qwen2.5-0.5B-Instruct-GGUF/resolve/main/qwen2.5-0.5b-instruct-q4_k_m.gguf"
with urlopen(u, timeout=120) as r, open(sys.argv[1]+".part","wb") as f: shutil.copyfileobj(r,f)' "$G" "${HF_ENDPOINT:-https://hf-mirror.com}" && mv "$G.part" "$G" || sleep 10; done
[ -s "$G" ] || { echo "FAIL: could not download the smoke model"; exit 1; }
MODEL=$G MODEL_ALIAS=smoke LLAMA_PORT=8000 LLAMA_CTX=4096 LLAMA_PARALLEL=1 tf-serve -lv 4 > /tmp/server.log 2>&1 &
P=$!
for i in $(seq 1 120); do curl -sf http://127.0.0.1:8000/health >/dev/null && break; kill -0 $P 2>/dev/null || break; sleep 2; done
curl -sf http://127.0.0.1:8000/health >/dev/null || { tail -40 /tmp/server.log; echo "FAIL: llama-server did not become ready"; exit 1; }
# -lv 4 above: the load_tensors "offloaded N/M layers" line is below the default verbosity (3).
# -ngl is left at llama.cpp's default ("auto", fit to free VRAM, as validated): require every layer on the GPU.
off=$(grep -oE 'offloaded [0-9]+/[0-9]+ layers to GPU' /tmp/server.log | tail -1 || true)
echo "${off:-no offload line}"
n=$(echo "$off" | grep -oE '[0-9]+/[0-9]+' || true); [ -n "$n" ] && [ "${n%/*}" = "${n#*/}" ] || { tail -60 /tmp/server.log || true; echo "FAIL: not all layers offloaded to the GPU"; exit 1; }
curl -sf http://127.0.0.1:8000/v1/models | grep -q '"smoke"' || { echo "FAIL: alias not in /v1/models"; exit 1; }
out=$(curl -sf http://127.0.0.1:8000/v1/chat/completions -H 'Content-Type: application/json' \
  -d '{"model":"smoke","messages":[{"role":"user","content":"Say hello in one word."}],"max_tokens":16}')
python3 -c 'import json,sys; d=json.loads(sys.argv[1]); c=d["choices"][0]["message"]["content"]; print("completion:", c.strip()[:60]); assert c.strip()' "$out"
# The patched path (chat_template_kwargs reasoning_effort "off") must not fail; its Qwen4 effect is checked with the real model.
curl -sf http://127.0.0.1:8000/v1/chat/completions -H 'Content-Type: application/json' \
  -d '{"model":"smoke","messages":[{"role":"user","content":"2+2?"}],"max_tokens":16,"chat_template_kwargs":{"reasoning_effort":"off"}}' >/dev/null \
  || { echo "FAIL: chat_template_kwargs reasoning_effort off was rejected"; exit 1; }
echo "kwargs reasoning_effort off: HTTP 200"
curl -sf http://127.0.0.1:8000/metrics | grep -q '^llamacpp:' || { echo "FAIL: no /metrics"; exit 1; }
kill $P
echo "SMOKE PASS"
