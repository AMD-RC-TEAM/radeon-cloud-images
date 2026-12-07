# world

Creative Factory's world app (`/apps/world/`, vivienfanghuagood/minimax-h3-gateway#110): ABot-World 0.5 Iris on
5 x W7900D, the code of the world-app that runs today (`radeon-cloud-global/world-app@sha256:708d14f3…`, built by hand
with Kaniko) rebuilt the way this repository builds. Creative Factory deploys `rc/world@<digest>` in `creative-apps`
(video-factory-backend `deploy/apps/world.yaml`) with the weights read-only from the model store
(radeon-cloud-model-serving `ingest/models/abot-world.json`).

## What the build does

It runs no app code: check sha256 and unpack, install one wheel with `--no-deps --no-index --require-hashes`, copy the
app, apply one patch.

| Input | What | From |
|---|---|---|
| `FROM` | `docker.io/rocm/pytorch`, the public base the runtime's torch links against | pinned by digest |
| `rc-artifacts/world-runtime` | one tar: `/opt/venv`, `/opt/sglang-src`, `/opt/abot-world` (ABot-World `bb5303eb`), hk-dsl 0.9.24, without antlr4 | exported from wm4's serving image `sglang-radeon-abot@sha256:6adb0654b144977d682b944690b8b16b462030e75e9d07c7c9635d087836bb02` |
| `rc-artifacts/world-hk-pin` | one tar: wm6's `hkcache-pin` (hk's GEMM decisions for the shard sizes, `WM6_HK_MIN_M=512`), without `rank*` | the pinned cache the running world-app uses |
| `wheels/antlr4_python3_runtime-4.9.3-py3-none-any.whl` | omegaconf's antlr4, which PyPI has only as an sdist | built once, below |
| `app/` | cr13's `world_app/` and page, wm2's `hk_route.py`, wm6's `ulysses.py` and `pin.py`, `start.sh` without the download and the seed copy | source |
| `kwin.patch` | wm4's window-key RoPE cache against Iris's `causal_model.py`, off unless `ABOT_KWIN_CACHE=1` | source |

The tars are made with `tar --sort=name --mtime=@0 --owner=0 --group=0 --numeric-owner`, so the same image gives the
same sha256.

The wheel: `pip wheel --no-deps --no-build-isolation --no-binary :all:` of
`antlr4-python3-runtime-4.9.3.tar.gz` (sha256 `f224469b4168294902bb1efa80a8bf7855f24c99aef99cbefc1bcd3cce77881b`, PyPI)
in a throwaway `python:3.12-slim` with `setuptools==69.5.1`, `wheel==0.43.0` and `SOURCE_DATE_EPOCH=0`. Two builds
gave the same file, sha256 `d2602315d7b74ccc7096d3be972280426f1bf5b701603092409fca2d29a21da2`. Its `setup.py` ran
there, never in this build.

## Pending

The base and both inputs carry zero digests in the Dockerfile. They are filled in, with `WORLD_RUNTIME_SHA256`,
`WORLD_HK_PIN_SHA256` and the base's tag (the ROCm and torch of wm4's image, also `image.yaml`'s `tag_regex` and the
smoke's `WORLD_SMOKE_HIP`), once the two inputs are on Harbor.

## Smoke

One W7900D can't hold the world, so the smoke checks the image: uid 10001, the GPU and GEMM speed, torch's HIP version
equal to wm4's image, the app's imports, antlr4 from the wheel (`INSTALLER` pip, `RECORD` present), the checkpoint link,
hk's decisions at `/opt/world-hk`, and no `HF_ENDPOINT` or download in `start.sh`. The world itself (5 cards, the first
frame) is checked at install on rc.
