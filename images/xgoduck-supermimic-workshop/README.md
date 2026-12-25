# XgoDuck SuperMimic · Workshop

**Purpose line (English, one sentence; the start of the catalog description):**
Train a walking policy for the XgoDuck biped from scratch with SuperMimic in MuJoCo Warp, on one Radeon W7900D GPU.

This image is the environment of the
[XgoDuck SuperMimic workshop](https://github.com/charyang-ai/xgoduck-supermimic-amd-workshop): in one notebook,
attendees train a goal-conditioned policy that imitates eight reference gaits of the 14-DoF XgoDuck (MicroDuck
configuration), from random weights, with a learned differentiable world model and short-horizon analytic policy
gradients (SHAC). They then evaluate it closed-loop in 256 randomized environments, render a replay video offline and
check the exported ONNX policy. Everything runs on **one GPU**; no model or dataset is downloaded or mounted.

The notebook is not in the image: the Radeon Cloud template clones the workshop repository into `/workspace` and opens
`xgoduck_supermimic_lab_en.ipynb`, so the notebook changes without an image rebuild. The image keeps a copy of the
repository at a pinned commit in `/opt/xgoduck-supermimic-workshop` (without the notebook, its replay video and recorded
rollout), which provides the XgoDuck task and BAM actuator packages and the scripts the smoke runs.

| Component | Version or source |
| --- | --- |
| Base | `rocm/pytorch:rocm7.2.4_ubuntu24.04_py3.12_pytorch_release_2.10.0` at the digest in `Dockerfile` (ROCm 7.2.4, Python 3.12, PyTorch 2.10.0) |
| ROCm Warp | 1.13.0+rocm.0, built from [`ROCm/warp@5035c8ed`](https://github.com/ROCm/warp/tree/5035c8edfa2fcc7b452978493fc3c9d1d31a5fa5) (`release/1.13.0.amd0`) for gfx1100 |
| Simulation | MuJoCo 3.10.0, MuJoCo Warp 3.8.1 (with the workshop's ROCm patch), mjlab 1.3.0 |
| Workshop packages | `mjlab_microduck` 0.1.0 and `better-actuator-models` 1.0.1 from [`charyang-ai/xgoduck-supermimic-amd-workshop@917c13a5`](https://github.com/charyang-ai/xgoduck-supermimic-amd-workshop/tree/917c13a5783322983ee1cb8d5e935ddbca3eeb05) (`vendor/`), editable from `/opt/xgoduck-supermimic-workshop` |
| Other Python packages | `requirements.txt` (ONNX Runtime 1.32.0, ipywidgets for the quiz, ...); JupyterLab 4.5.6 from `add_jupyterlab.sh` |

## Quick start

Start from the XgoDuck SuperMimic template: it uses one W7900D, clones the workshop repository into the persistent
`/workspace` and opens the notebook. Run the cells in order; the from-scratch training cell takes about 20 minutes on a
W7900D (8192 environments, 1200 iterations, about 16 GB of VRAM). The first cell that runs physics also compiles
Warp's kernels for the GPU (a few minutes); they are cached in the clone's `.warp-cache`, so later launches with the
same `/workspace` skip that.

For a manual instance on this image, clone the repository yourself:

```bash
cd /workspace && git clone https://github.com/charyang-ai/xgoduck-supermimic-amd-workshop.git
python3 -c 'import torch, warp, mujoco_warp, mjlab, mjlab_microduck; print(torch.__version__, warp.__version__)'
```

The image sets `MUJOCO_GL=osmesa` (offline rendering) and `XGO_HIP_GRAPHS=0`, also for SSH sessions. It has no
`ENTRYPOINT` or `CMD` of its own; Radeon Cloud supplies the launch command.

## How it is built

1. `Dockerfile` starts from the public ROCm PyTorch image pinned by tag and digest and adds MuJoCo's OSMesa/GL
   libraries, ffmpeg and 7zip with `add_packages.sh` (Ubuntu archive only, nothing removed).
2. ROCm Warp is built from its pinned commit with `build_lib.py --hip-arch=gfx1100 --hipcc-options="-Xarch_device
   -fno-inline"`, as ROCm/warp's `docker/rocm/Dockerfile` does. Its CPU backend links the prebuilt LLVM 18.1.3
   libraries that `build_lib.py` would fetch with packman; `fetch.py` downloads them and checks their sha256. Kernels
   written in Python (all of MuJoCo Warp) are compiled at run time for the GPU present.
3. `requirements.txt` is installed with `--no-deps`, with every base package as a constraint, so nothing in the base is
   replaced. The versions are those the workshop was validated with, except four that the base's `pillow` 12.2.0 and
   `typing_extensions` 4.15.0 hold back: `mjviser` 0.0.14, `pydantic` 2.13.5, `pydantic_core` 2.46.5, `anyio` 4.14.2.
4. `fetch.py` downloads the workshop repository at its pinned commit; the two `vendor/` packages are installed in
   editable mode, as the workshop's `scripts/setup_rocm_env.sh` does, and `scripts/patch_mjwarp_rocm.py` patches MuJoCo
   Warp (raycast-only sensor contexts skip HIP texture uploads; physics and sensor geometry are unchanged).
   `pip check` lists the requirements `mjlab_microduck` declares for its CUDA and Hugging Face setup (`torch==2.9.1`,
   `warp-lang==1.12.0`, `huggingface-hub`, `rustypot`); on ROCm the workshop installs it with `--no-deps` and uses the
   versions above, which is what the image does too.
5. `add_openssh.sh` and `add_jupyterlab.sh` bake in sshd (no host keys) and a pinned JupyterLab without changing any
   installed package.

To update the workshop packages, change `WORKSHOP_COMMIT` in `Dockerfile` to a new full commit of the workshop
repository. Notebook-only changes need no image change.

A local Docker build takes about 11 minutes (most of it the apt and PyPI downloads; the Warp step takes under 2
minutes) and adds about 1.3 GB of layers to the base.

## Smoke

`smoke.sh` runs on one gfx1100 W7900D after the CI build, in the smoke Job's limits (8 CPUs, 48 GiB), in about
4 minutes (most of it compiling Warp's kernels). It checks the JupyterLab launch fast path, sshd and that no notebook is baked in; PyTorch and Warp on the
same GPU (Warp kernels on the GPU and CPU, and writing into a torch tensor through `wp.from_torch`); an OSMesa render of
the XgoDuck scene; the notebook's smoke training (64 environments x 8 iterations, through checkpoint and ONNX export)
and the ONNX-versus-PyTorch check; a seeded closed-loop evaluation of the bundled 1200-iteration checkpoint (256
environments x 20 s with the real-robot runtime and hardware randomization; at least 236/256 must survive, the
reference run on a W7900D had 252/256 and a mean joint error of 1.74 degrees; this image gave 250/256 and 251/256
with 1.73 and 1.74 degrees in two runs); a Jupyter server answering HTTP; and the GEMM speed floor. It does not open the notebook or run the 20-minute
training.

## Release and catalog

1. The PR `validate` check parses the image and release settings; the `smoke` check builds with Kaniko and runs the
   checks above. Both must pass before merging.
2. Merging releases `rc/xgoduck-supermimic-workshop:rc-current`; the previous digest stays available for rollback.
3. The workshop is meant to ship as a Gallery template on a fixed-version row of this image (one W7900D, persistent
   `/workspace`, repository `charyang-ai/xgoduck-supermimic-amd-workshop`, notebook `xgoduck_supermimic_lab_en.ipynb`),
   not as a picker row.
