# Local Inpainting · Workshop

**Purpose line (English, one sentence; rc-ops uses it as the start of the picker description):**
The Local Inpainting workshop on a Radeon Cloud W7900D: repaint a masked part of a photo (remove an object, swap clothes from a reference, restyle, or add something from a text prompt) with Qwen-Image-Edit-2511 in ComfyUI and a Gradio WebUI.

The environment of the workshop notebook (below) for the 12-19 Shenzhen workshop: participants run four edits through
ComfyUI's API from the notebook, watch the GPU while it samples, and then use the same workflow from a Gradio WebUI
shared through rc-tunnel. The notebook is not in the image: the Gallery template clones the workshop repository into
`/workspace`.

| Component | Pinned source or runtime path |
| --- | --- |
| Base | `rocm/pytorch:rocm7.2.1_ubuntu24.04_py3.12_pytorch_release_2.9.1` (ROCm 7.2.1, PyTorch 2.9.1, Python 3.12), pinned by digest; none of its packages is changed |
| ComfyUI | `/opt/ComfyUI` (`COMFYUI_DIR`), v0.29.0 at commit `a8c44f9b`; pinned host memory, async offload and dynamic VRAM off by default ([`rc_memory_defaults.py`](rc_memory_defaults.py), as in `images/comfyui`) |
| Custom nodes | `/opt/ComfyUI/custom_nodes`: ComfyUI-EditUtils, Comfyui-QwenEditUtils, ComfyUI_LayerStyle, comfy_mtb, Comfyui_TTP_Toolset, ComfyUI-KJNodes and ComfyUI-RMBG (BEN2), at the commits in [`Dockerfile`](Dockerfile); each directory keeps its commit in `.source-commit` |
| Python packages | [`requirements.txt`](requirements.txt): 111 exact versions over the base, installed with `--no-deps` (Gradio 6.20.0, transformers 5.24.1, OpenCV 5.1) |
| Workshop app | `/opt/local-inpainting` at commit `9fff11be`: `app.py` (the Gradio WebUI, port 7860), `workflow.json`, the sample photos in `image/`, `one_click_start.sh`, `stop.sh` and `scripts/` (`prepare_models.sh`, `models.sha256`, `validate_setup.py`) |

No models are in the image, and there is no `CMD`/`ENTRYPOINT` of its own.

## Notebook

- Repository: <https://github.com/Kaihui-AMD/local-inpainting-workshop>
- Notebook: `local-inpainting-radeon-workshop.ipynb` (in Chinese),
  [at commit `9fff11be`](https://github.com/Kaihui-AMD/local-inpainting-workshop/blob/9fff11befca0a33c292697a4e4351a2945443880/local-inpainting-radeon-workshop.ipynb)
- Template: clone the repository at commit `9fff11befca0a33c292697a4e4351a2945443880`, the same commit as
  `WORKSHOP_COMMIT` in the Dockerfile, so the notebook matches `/opt/local-inpainting`; open
  `local-inpainting-radeon-workshop.ipynb`; image `Local Inpainting · Workshop`; 1 GPU; Persistent /workspace.
  When the workshop repository moves on, bump `WORKSHOP_COMMIT` and the template's commit together.

## Models

The workflow needs six files, about 32 GB, in ComfyUI's model layout. Each comes from a fixed commit of its upstream
repository; `scripts/models.sha256` in the workshop repository has their sha256:

| Path in the models directory | Source repository @ commit, file | Size (bytes) | sha256 |
| --- | --- | --- | --- |
| `diffusion_models/Qwen-Image-Edit-2511-FP8_e4m3fn.safetensors` | ModelScope `1038lab/Qwen-Image-Edit-2511-FP8` @ `f06b43fe21ee8a1ec3f072ad671db3bea70888e2`, `Qwen-Image-Edit-2511-FP8_e4m3fn.safetensors` | 20,430,635,176 | `c2555340fe05ce5316bcd54f38a4ffbd117b579d15ef53be73a7faf68ad8a1e1` |
| `text_encoders/qwen_2.5_vl_7b_fp8_scaled.safetensors` | Hugging Face `Comfy-Org/HunyuanVideo_1.5_repackaged` @ `1405a2b738c29b890cf6d03fc038d8d3e92eeed7`, `split_files/text_encoders/qwen_2.5_vl_7b_fp8_scaled.safetensors` | 9,384,670,680 | `cb5636d852a0ea6a9075ab1bef496c0db7aef13c02350571e388aea959c5c0b4` |
| `loras/Qwen-Image-Edit-2511-Lightning-4steps-V1.0-bf16.safetensors` | Hugging Face `lightx2v/Qwen-Image-Edit-2511-Lightning` @ `107d238d68b8387e32843d0b4a2e24ceb0d3ad86`, `Qwen-Image-Edit-2511-Lightning-4steps-V1.0-bf16.safetensors` | 849,608,296 | `22226e8d05d354bb356627d428809f5afd7819399b077238a2b70a82883a904f` |
| `vae/qwen_image_vae.safetensors` | Hugging Face `Comfy-Org/Qwen-Image_ComfyUI` @ `1f12b17be14c89b026c51a91d67c32f84bb047bc`, `split_files/vae/qwen_image_vae.safetensors` | 253,806,246 | `a70580f0213e67967ee9c95f05bb400e8fb08307e017a924bf3441223e023d1f` |
| `RMBG/BEN2/BEN2_Base.pth` | Hugging Face `1038lab/BEN2` @ `7e1bfdf0b53c9d93d82ed2bccf240ba33b3aed38`, `BEN2_Base.pth` | 1,134,584,206 | `926144a876bda06f125555b4f5a239ece89dc6eb838a863700ca9bf192161a1c` |
| `RMBG/BEN2/BEN2.py` | Hugging Face `1038lab/BEN2` @ `7e1bfdf0b53c9d93d82ed2bccf240ba33b3aed38`, `BEN2.py` | 53,513 | `16e6132faefc112ea97072b93df40c847a33aad7c04a2e578b417e9ebb6094a7` |

The download URLs are `https://www.modelscope.cn/models/<repo>/resolve/<commit>/<file>` for ModelScope and
`$HF_ENDPOINT/<repo>/resolve/<commit>/<file>` for Hugging Face (default `HF_ENDPOINT=https://hf-mirror.com`).

**Mount for an event.** A read-only volume at **`/models/local-inpainting`** with exactly the layout of the first
column is used directly and nothing is downloaded. To prepare it on any machine with network access (aria2 or wget):

```bash
git clone https://github.com/Kaihui-AMD/local-inpainting-workshop && cd local-inpainting-workshop
git checkout 9fff11befca0a33c292697a4e4351a2945443880
MODELS_DIR=/path/to/local-inpainting scripts/prepare_models.sh --download --no-link   # the six files at the commits above
MODELS_DIR=/path/to/local-inpainting scripts/prepare_models.sh --verify --no-link     # sha256 of every file, 1-2 min
```

**Without a mount.** `scripts/prepare_models.sh` (section 2 of the notebook) uses the first complete copy it finds in
`/opt/ComfyUI/models`, `/models/local-inpainting`, `/models`, `/workspace/models` or `~/models` (`MODELS_DIR` overrides
the search) and links the files into `/opt/ComfyUI/models`. With `--download` and no complete copy, it downloads them
into `/workspace/models`, so with Persistent /workspace this happens once per user.

## Quick start

On Radeon Cloud the notebook opens in `/workspace` from the Gallery. Run it from the top: section 2 prepares the models,
section 3 starts ComfyUI in a terminal (`cd /opt/ComfyUI && python main.py --listen 0.0.0.0 --port 8188`), sections 4
to 6 run the edits and plot GPU use, and section 7 starts the WebUI on 7860
(`/opt/local-inpainting/one_click_start.sh --webui-only`, which installs rc-tunnel from
`/var/run/secrets/frp-self-service` and prints the public URL).

Outside the platform (JupyterLab on 8888; the WebUI on 7860 once started from the notebook):

```bash
docker run --device /dev/kfd --device /dev/dri --group-add video --group-add render --shm-size 16g \
  -v /path/to/local-inpainting:/models/local-inpainting:ro -v /path/to/local-inpainting-workshop:/workspace \
  -p 8888:8888 -p 7860:7860 <image> \
  jupyter lab --notebook-dir=/workspace --ip=0.0.0.0 --port=8888 --allow-root --no-browser
```

## What fits

- **GPU:** one W7900D (48 GB). The loaded models take about 28.5 GB of GPU memory and peak at about 31 GiB during an
  edit. On 32 GB GPUs BEN2 (loaded by its node, outside ComfyUI's memory management) runs out of memory once ComfyUI has
  filled the GPU; start ComfyUI with `--reserve-vram 4` there.
- **System memory:** about 21 GiB at the peak, so a 1-GPU instance (55 GB) is enough.
- **Image:** about 45 GB uncompressed: the ROCm 7.2.1 base and about 10 GB of ComfyUI, nodes and Python packages.
- **Workspace:** 32 GB for the models when they are downloaded instead of mounted.

## How it is built

From pinned sources only:

| What | Pinned as | Fetched from (build argument to override) |
| --- | --- | --- |
| aria2 | Ubuntu 24.04 package ([`add_packages.sh`](add_packages.sh), the distribution archive only) | `APT_MIRROR`, default `mirrors.aliyun.com` |
| ComfyUI, the seven nodes, the workshop app | commits in `Dockerfile` | `codeload.github.com` ([`fetch_src.py`](fetch_src.py), with retries) |
| Python packages | [`requirements.txt`](requirements.txt), exact versions, `--no-deps` | `PIP_INDEX_URL` |
| JupyterLab, OpenSSH server | [`add_jupyterlab.sh`](add_jupyterlab.sh), [`add_openssh.sh`](add_openssh.sh), as in the other images | `PIP_INDEX_URL`, `APT_MIRROR` |

`requirements.txt` is ComfyUI v0.29.0's `requirements.txt` plus the workshop's `requirements-workshop.txt`, resolved
against the base with every base package as a constraint. The pip step uses the same constraints, so the build fails
rather than replacing a base package (with Kaniko's `--use-new-run`, a deleted base file comes back, and a replaced
package would leave two versions in the image). No `RUN` step executes code from the fetched trees. Like the other
ComfyUI images, the image sets `TORCH_BLAS_PREFER_HIPBLASLT=0` (rocBLAS for torch matmuls on gfx1100).

## Smoke

[`smoke.sh`](smoke.sh) needs no models: the JupyterLab launch fast path, sshd, gfx1100 in torch, ComfyUI starting with
no node import failure and without pinned memory, async offload or dynamic VRAM, `one_click_start.sh --webui-only`
(which checks every node type of `workflow.json` against ComfyUI and starts the WebUI on 7860), and
`torch_gemm_floor`.

## Validation

On 12-11, on a W7900D test machine (gfx1100, outside the CI cluster):

- `python3 tools/release.py local-inpainting --dry-run` and the rest of `validate` pass.
- `docker build` of this directory passes (Tsinghua mirrors for `PIP_INDEX_URL` and `APT_MIRROR` from that machine).
  None of the 44,077 files of the base's `/opt/venv` is deleted, and numpy and typing_extensions keep the base's single
  `dist-info`, so the result does not depend on how the builder records deletions.
- `smoke.sh` under the smoke Job's limits (one GPU, 48 GiB, 8 CPUs) prints `SMOKE PASS` after 16 s:

  ```text
  jupyterlab: launch fast path OK
  jupyterlab: layer added 66 packages and changed none
  ComfyUI on 8188 with the custom nodes loaded and the memory defaults off
  WebUI on 7860
  gemm float32 4096^3: 24.2 TFLOPS (floor 12.0), blas=_BlasBackend.Cublas
  gemm bfloat16 4096^3: 83.6 TFLOPS (floor 60.0), blas=_BlasBackend.Cublas
  SMOKE PASS
  RC-VERSIONS {"ROCm":"7.2.1","Python":"3.12","PyTorch":"2.9.1","ComfyUI":"0.29.0"}
  ```

- The whole notebook, executed with `jupyter nbconvert --execute` in a container sized like a 1-GPU instance (55 GiB),
  with the models mounted read-only at `/models/local-inpainting` and the workshop repository at `9fff11be` in
  `/workspace`, runs without errors in 205 s. Section 2 uses the mount (nothing is downloaded) and every file passes its
  sha256 check. The edits took 30.3 s for the first one (object removal, including loading the models), 33.4 s (clothes
  swap with BEN2), 18.1 s (restyle) and 10.5 s (text-guided generation); 4 and 8 steps took 12.0 s and 19.5 s. GPU use
  peaked at 100% and GPU memory at 30.9 of 48 GiB. `one_click_start.sh --webui-only --no-tunnel` then serves the
  WebUI on 7860.
