# Build on SGLang Â· Qwen4-35B-A3B Q4 on Radeon PRO W7900D (gfx1100)

## Run the contest model

On a single W7900D, download the weights and start the server from the terminal:

```bash
cd /opt/contest && python download.py && bash serve.sh
```

The image contains the SGLang adapter and a HIP build of
[llama.cpp](https://github.com/ggml-org/llama.cpp/tree/8fc66207115f6d567061819b19b01c632b1d4de9)
for GGUF execution. The weights are downloaded separately. The launcher selects the private libraries
under `/opt/contest/lib` for this process. Use the contest launcher for this Q4 model.

The image smoke test checks that the bridge loads, then runs the standard SGLang text and image
tests below. Qwen4 concurrency and context-length tests require a separate run with the downloaded weights.

## Serving profiles

The default launcher keeps synchronous scheduling. To test the throughput
profile, run `RC_ASYNC=1 RC_OVERLAP=1 bash serve.sh`. RC_ASYNC stages logits
in two reusable pinned CPU buffers with an event fence per buffer. RC_OVERLAP
lets SGLang overlap scheduling with execution. The switches are independent.
For interactive workloads compare time to first token before enabling both.
The GGUF engine also prefetches rows of the host-mapped embedding table.

All active requests share 131072 tokens by default. The scheduler reserves
one slot per running request (up to 32). This adapter supports text generation
on one GPU. It does not provide prompt logprobs, vision or prefix reuse.
The small HF config in prepare.py describes scheduler bookkeeping only.
Use device-level VRAM measurements for the actual GGUF model and KV cache.

## Standard SGLang models

SGLang (commit `51b27f7`, August 2026) with the RDNA3 plugin `sglang-radeon-rdna3` 0.2.0 and `sgl-kernel` built for
gfx1100, on ROCm 7.2.4 / PyTorch 2.10. LLM serving and SGLang-Diffusion (image generation).

Start a server with the usual command; no extra flags are needed in this image:

```bash
python -m sglang.launch_server --model-path Qwen/Qwen2.5-7B-Instruct --host 0.0.0.0 --port 30000
# or: sglang serve --model-path Qwen/Qwen2.5-7B-Instruct --host 0.0.0.0 --port 30000
```

This image changes two SGLang defaults (`rc_sglang_defaults.py`; an explicit flag always wins):
- the attention backend defaults to `triton` (SGLang's ROCm default, aiter, is for Instinct GPUs and fails on gfx1100);
- CUDA/HIP graphs are **off**, because graph capture hangs on gfx1100. Throughput is therefore not tuned; do not
  use this image for benchmarks that assume graphs. `RC_SGLANG_CUDA_GRAPH=1` leaves SGLang's own setting.

Models download from Hugging Face; set `HF_ENDPOINT` to a mirror if huggingface.co is not reachable.

## Image generation (SGLang-Diffusion)

```bash
sglang serve --model-path Qwen/Qwen-Image-2.1 --host 0.0.0.0 --port 30010
curl http://127.0.0.1:30010/v1/images/generations -H 'Content-Type: application/json' \
  -d '{"prompt": "a red apple on a wooden table", "size": "1024x1024", "n": 1}'
```
- On one Radeon PRO W7900D (48 GB; checked by the image smoke): Qwen-Image-2.1 (7.1B parameters, about 15 GB in bf16) fits on one card
  without offload. Larger diffusion models may need `--component-residency text_encoder=component-offload` or more cards.
- Qwen-Image-2.1 is not in this SGLang version's native model list; it runs through SGLang's generic diffusers path,
  which is why the image carries diffusers 0.43 (SGLang's own pin, 0.37, predates that model).
- Output format: in this image, a request without `output_format` returns PNG. Upstream SGLang defaults to JPEG, which
  fails with HTTP 500 for models that return images with an alpha channel, such as Qwen-Image. Asking for
  `"output_format": "jpeg"` explicitly still hits that upstream bug with those models; use `png` or `webp`.
- Not included because they are CUDA-only: `nvidia-modelopt` (NVFP4/FP8 quantized checkpoints), `st_attn` and `vsa`
  (sparse/sliding-tile attention backends). Models that need them do not run here.
