# Build on SGLang | Qwen4-35B-A3B Q4 on gfx1100

From a terminal with one 48 GiB GPU and at least 40 GB available under /workspace:

    cd /opt/contest && python download.py && bash serve.sh

This TP=1 text-only port registers Qwen4NativeForCausalLM through SGLang's external model
registry. SGLang runs all 40 decoder layers, with 30 GDN layers using SGLang FLA kernels
and 10 QSA layers using the paged KV pool. Triton kernels handle routed experts and
sparse attention. The large PLE table stays mapped on the CPU. GGUF is only the weight
format. The launcher expects the exact two UD-Q4_K_M shards verified by download.py.
The pool config describes the ten KV layers. A separate state tensor serves each GDN.
The 131072 token budget is shared across up to 32 requests. Prefix reuse, overlap,
and graph capture are disabled. Use only the supplied launcher and tokenizer.

The first command downloads the two shards and tokenizer from ModelScope and verifies
their SHA-256 checksums. For offline use, mount the verified files at the paths in
`checksums.txt` under `RC_DATA` (default `/workspace`). From `/opt/contest` run

    (cd "${RC_DATA:-/workspace}" && sha256sum -c /opt/contest/checksums.txt) && bash serve.sh

The server listens on 127.0.0.1:30000. The contest smoke test checks the GPU,
launches this server, checks two chat responses and verifies a finite decode.
This candidate uses the specified GGUF layout only. Confirm the organizer's
checkpoint matches before comparing contest scores.

After startup, benchmark from a second terminal with

    cd /opt/contest
    python bench.py --model qwen4 --tokenizer /workspace/token/tokenizer-compat --seed 235 --concurrency 1-32 --inputs 128 --output 64 --rounds 3 --jsonl /workspace/sweep.jsonl
