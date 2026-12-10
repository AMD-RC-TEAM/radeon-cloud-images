# Local Inpainting · Workshop

**Purpose line (English, one sentence; rc-ops uses it as the start of the picker description):**
The Local Inpainting workshop on a Radeon Cloud W7900D: repaint a masked part of a photo (remove an object, swap clothes from a reference, restyle, or add something from a text prompt) with Qwen-Image-Edit-2511 in ComfyUI and a Gradio WebUI.

The environment of the workshop notebook
([github.com/Kaihui-AMD/local-inpainting-workshop](https://github.com/Kaihui-AMD/local-inpainting-workshop),
`local-inpainting-radeon-workshop.ipynb`, in Chinese): participants run four edits through ComfyUI's API from the
notebook, watch the GPU while it samples, and then use the same workflow from a Gradio WebUI shared through
rc-tunnel. The notebook is not in the image: the Radeon Cloud template clones the workshop repository into
`/workspace`, so notebook updates need no image rebuild.

| Component | Pinned source or runtime path |
| --- | --- |
| Base | `rocm/pytorch:rocm7.2.1_ubuntu24.04_py3.12_pytorch_release_2.9.1` (ROCm 7.2.1, PyTorch 2.9.1, Python 3.12), pinned by digest |
| ComfyUI | `/opt/ComfyUI` (`COMFYUI_DIR`), v0.29.0 at commit `a8c44f9b`; pinned host memory, async offload and dynamic VRAM off by default ([`rc_memory_defaults.py`](rc_memory_defaults.py), as in `images/comfyui`) |
| Custom nodes | `/opt/ComfyUI/custom_nodes`: ComfyUI-EditUtils, Comfyui-QwenEditUtils, ComfyUI_LayerStyle, comfy_mtb, Comfyui_TTP_Toolset, ComfyUI-KJNodes and ComfyUI-RMBG (BEN2), at the commits in [`Dockerfile`](Dockerfile); each directory keeps its commit in `.source-commit` |
| Python packages | [`requirements.txt`](requirements.txt): 113 exact versions over the base, installed with `--no-deps` (Gradio 6.20.0, transformers 5.24.1, OpenCV 5.1); torch, torchvision and triton stay the base's |
| Workshop app | `/opt/local-inpainting` at commit `b98f447d`: `app.py` (the Gradio WebUI, port 7860), `workflow.json`, the sample photos in `image/`, `one_click_start.sh`, `stop.sh` and `scripts/` (`prepare_models.sh`, `models.sha256`, `validate_setup.py`) |

No models are in the image, and there is no `CMD`/`ENTRYPOINT` of its own.

## Models

The workflow needs six files, about 32 GB, in ComfyUI's model layout:

| Path (under a models directory) | Source | Size |
| --- | --- | --- |
| `diffusion_models/Qwen-Image-Edit-2511-FP8_e4m3fn.safetensors` | ModelScope `1038lab/Qwen-Image-Edit-2511-FP8` | 20.4 GB |
| `text_encoders/qwen_2.5_vl_7b_fp8_scaled.safetensors` | Hugging Face `Comfy-Org/HunyuanVideo_1.5_repackaged` (`split_files/text_encoders/`) | 9.4 GB |
| `loras/Qwen-Image-Edit-2511-Lightning-4steps-V1.0-bf16.safetensors` | Hugging Face `lightx2v/Qwen-Image-Edit-2511-Lightning` | 0.85 GB |
| `vae/qwen_image_vae.safetensors` | Hugging Face `Comfy-Org/Qwen-Image_ComfyUI` (`split_files/vae/`) | 0.25 GB |
| `RMBG/BEN2/BEN2_Base.pth`, `RMBG/BEN2/BEN2.py` | Hugging Face `1038lab/BEN2` | 1.1 GB |

`/opt/local-inpainting/scripts/prepare_models.sh` (run by section 2 of the notebook) uses the first complete copy it
finds in `/opt/ComfyUI/models`, **`/models/local-inpainting`**, `/models`, `/workspace/models` or `~/models`, and links
the files into `/opt/ComfyUI/models`. With `--download` and no complete copy, it downloads into `/workspace/models`
(through `HF_ENDPOINT`, default hf-mirror.com, and ModelScope; aria2 with 16 connections per file), so with
**Persistent /workspace** the download happens once. `--verify` checks every file against `scripts/models.sha256`.

For an event, a pre-loaded read-only volume at `/models/local-inpainting` with the layout above is used directly and
nothing is downloaded.

## Quick start

On Radeon Cloud the workshop is launched from its Gallery notebook, which opens in `/workspace`. Run the notebook from
the top: section 2 prepares the models, section 3 starts ComfyUI in a terminal
(`cd /opt/ComfyUI && python main.py --listen 0.0.0.0 --port 8188`), sections 4 to 6 run the edits and plot GPU use,
and section 7 starts the WebUI on 7860 (`/opt/local-inpainting/one_click_start.sh --webui-only`, which installs
rc-tunnel from `/var/run/secrets/frp-self-service` and prints the public URL).

Outside the platform (JupyterLab on 8888, the WebUI on 7860 once started from the notebook):

```bash
docker run --device /dev/kfd --device /dev/dri --group-add video --group-add render --shm-size 16g \
  -v /path/to/models:/models/local-inpainting:ro -v /path/to/local-inpainting-workshop:/workspace \
  -p 8888:8888 -p 7860:7860 <image> \
  jupyter lab --notebook-dir=/workspace --ip=0.0.0.0 --port=8888 --allow-root --no-browser
```

## What fits

- **GPU:** one W7900D (48 GB). The loaded models take about 28.5 GB of GPU memory, and the smoke's two edits peaked at
  31.2 GiB. On 32 GB GPUs ComfyUI fills the memory with the edit models, and BEN2 (loaded by its node, outside
  ComfyUI's memory management) then runs out of memory; start ComfyUI with `--reserve-vram 4` there.
- **System memory:** the smoke peaked at 21.3 GiB under its 48 GiB limit, so a 1-GPU instance (55 GB) is enough.
- **Image:** 45.4 GB uncompressed: the ROCm 7.2.1 base and about 10 GB of ComfyUI, nodes and Python packages.
- **Workspace:** 32 GB for the models when they are downloaded (no mount); the notebook writes its results to
  `outputs/` next to itself.

## How it is built

From pinned sources only:

| What | Pinned as | Fetched from (build argument to override) |
| --- | --- | --- |
| aria2 | Ubuntu 24.04 package ([`add_packages.sh`](add_packages.sh), the distribution archive only) | `APT_MIRROR`, default `mirrors.aliyun.com` |
| ComfyUI, the seven nodes, the workshop app | commits in `Dockerfile` | `codeload.github.com` ([`fetch_src.py`](fetch_src.py), with retries) |
| Python packages | [`requirements.txt`](requirements.txt), exact versions, `--no-deps` | `PIP_INDEX_URL` |
| JupyterLab, OpenSSH server | [`add_jupyterlab.sh`](add_jupyterlab.sh), [`add_openssh.sh`](add_openssh.sh), as in the other images | `PIP_INDEX_URL`, `APT_MIRROR` |

`requirements.txt` is ComfyUI v0.29.0's `requirements.txt` plus the workshop's `requirements-workshop.txt`, resolved
against the base with the versions of the image the workshop was validated with (12-01), so the packages match it
exactly; only numpy (2.4.4 to 2.2.6) and typing_extensions (4.15.0 to 4.16.0) of the base change. The build fails if
torch is no longer the base's ROCm build. Like the other ComfyUI images, the image sets `TORCH_BLAS_PREFER_HIPBLASLT=0`
(rocBLAS for torch matmuls on gfx1100).

To update the workshop app, bump `WORKSHOP_COMMIT`; to update ComfyUI or a node, bump its commit and re-resolve
`requirements.txt`.

## Smoke

[`smoke.sh`](smoke.sh) checks, on one W7900D: the JupyterLab launch fast path, sshd, gfx1100 in torch, ComfyUI v0.29.0,
that `app.py` imports, and the memory defaults. It then runs `prepare_models.sh --download --verify` with
`MODELS_DIR=$HF_HOME/local-inpainting/models`, so on the CI node the ~32 GB are downloaded into the persistent HF
cache only by the first smoke, and every file is checked by sha256. ComfyUI must start with no node import failure and
with every node type of `workflow.json` registered. The notebook's first two examples then run through `app.py`'s own
API helpers: object removal on a 1920x1080 photo (the masked area must change, and every pixel outside the crop that
the workflow takes around the mask must be unchanged) and a clothes swap whose reference image goes through BEN2 on the
GPU. Last, `one_click_start.sh --webui-only --no-tunnel` must serve the WebUI on 7860, and `torch_gemm_floor` checks
matmul speed.

## Validation

On 12-10, on a W7900D test machine (gfx1100, outside the CI cluster):

- `python3 tools/release.py local-inpainting --dry-run` passes.
- `docker build` of this directory (with Tsinghua mirrors for `PIP_INDEX_URL` and `APT_MIRROR`, which are faster than
  the default mirrors from that machine) finishes in about 29 minutes, most of it fetching the eight source tarballs
  from codeload. The 113 packages of `requirements.txt` then have exactly the versions of the 12-01 image the workshop
  was validated with, and no other package of the base changes.
- `smoke.sh` under the smoke Job's limits (one GPU, 48 GiB, 8 CPUs, `HF_HOME=/hf-cache`, the models already in the
  cache) prints `SMOKE PASS` after 114 s:

  ```text
  models: ready in /hf-cache/local-inpainting/models (30G, 20 s)
  ComfyUI on 8188: all 27 node types of workflow.json registered
  object removal: 1920x1056 in 35 s (includes loading the models), mean change 51/255 in the mask, 81% of all pixels unchanged, none outside the crop
  clothes swap with BEN2: 1056x1888 in 39 s, mean change 135/255 in the mask
  WebUI: one_click_start.sh --webui-only serves Gradio on 7860
  gemm float32 4096^3: 23.4 TFLOPS (floor 12.0), blas=_BlasBackend.Cublas
  gemm bfloat16 4096^3: 80.1 TFLOPS (floor 60.0), blas=_BlasBackend.Cublas
  SMOKE PASS
  RC-VERSIONS {"ROCm":"7.2.1","Python":"3.12","PyTorch":"2.9.1","ComfyUI":"0.29.0"}
  ```

  Peak memory was 21.3 GiB (system) and 31.2 GiB (GPU). The first smoke in CI also downloads the ~32 GB of models into
  `/hf-cache/local-inpainting/models`.

With the workshop's own image (the same packages, ComfyUI's upstream memory defaults), the notebook's edits took
11 s (object removal), 10 s (text-guided generation), 17 s (restyle) and 33 s (clothes swap) once the models were
loaded, and about 30 s for the first one.
