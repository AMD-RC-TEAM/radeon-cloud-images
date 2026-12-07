# Dream Circuit Lap

**Purpose line (English, one sentence; the start of the catalog description):**
The Dream Circuit Lap course on Radeon Cloud W7900 GPUs: design a fictional race track and film one onboard lap with ComfyUI, Qwen Image 2.1 and MiniMax H3.

ComfyUI v0.45.0 (commit `989d93d0`) on ROCm 7.14.1 / PyTorch 2.12 / Python 3.12 (the PyTorch · Stable base), with
JupyterLab and what the course's `notebooks/cloud.ipynb` (and `cloud_en.ipynb`) expects to find. The course is not in
the image: the Radeon Cloud template clones [dream-circuit-lap](https://github.com/wangxunx/dream-circuit-lap) into
`/workspace`, so course updates need no image rebuild.

| Component | Pinned source or runtime path |
| --- | --- |
| ComfyUI | `/opt/ComfyUI` (`COMFY_DIR`), packages in `requirements.txt` (the same set as `images/comfyui`) |
| Cloud nodes | `custom_nodes/ComfyUI-AMD-Qwen-Image-2.1` and `custom_nodes/ComfyUI-AMD-MiniMaxH3`, commits in `Dockerfile` |
| Car edit models (17 GB) | not in the image: a read-only mount at `/models/dream-circuit-lap/Qwen-Image-2.1` if the platform provides one, else downloaded on demand into `$DREAM_CIRCUIT_MODELS_DIR` (`/workspace/dream-circuit-lap/models/qwen-image-2.1`); found by ComfyUI through `extra_model_paths.yaml`; Comfy-Org/Qwen-Image-2.1 files in `models.txt` |
| Media and fonts | `/opt/dream-circuit-lap/{media,fonts}` (`DREAM_CIRCUIT_MEDIA_CACHE`, `F1_FONT_REGULAR`, `F1_FONT_BOLD`), from the course's `media/manifest.json` at `COURSE_COMMIT` (kept as `/opt/dream-circuit-lap/manifest.json`) |

- Start: run the notebook's setup cells; `scripts/start_comfyui_cloud.sh` starts ComfyUI on 8188 and exposes it with
  rc-tunnel.
- Keyframes and videos run on the H3 gateway (an H3 key from https://h3.oneclickamd.ai, saved to
  `/opt/ComfyUI/user/h3_gateway_api_key.txt` by the notebook); only the car edit runs on the local GPU.
- Car edit models: only the car edit (route B of chapter 4) needs them, so nothing is downloaded at start. The
  notebook's model cell runs `/opt/dream-circuit-lap/fetch_models.sh --check`, and without `--check` when the user
  asks for the download. For an event, a pre-loaded read-only mount at `/models/dream-circuit-lap/Qwen-Image-2.1`
  with the `models.txt` layout (`diffusion_models/`, `text_encoders/`, `vae/`) is used directly and nothing is
  downloaded.
  Downloaded files are verified and kept in the workspace, so restarts do not download again.
- Updating the course's nodes or media: bump `QWEN_NODE_COMMIT`, `H3_NODE_COMMIT` or `COURSE_COMMIT` in `Dockerfile`.
