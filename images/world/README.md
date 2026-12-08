# world

Creative Factory's world app (`/apps/world/`, vivienfanghuagood/minimax-h3-gateway#110): ABot-World 0.5 Iris on
5 x W7900D, the code of the world-app that runs today (`radeon-cloud-global/world-app@sha256:708d14f3…`, built by hand
with Kaniko) rebuilt the way this repository builds. Creative Factory deploys `rc/world@<digest>` in `creative-apps`
(video-factory-backend `deploy/apps/world.yaml`) with the weights read-only from the model store
(radeon-cloud-model-serving `ingest/models/abot-world.json`).

## What the build does

It runs no app code: check sha256 and unpack, install one wheel with `--no-deps --no-index --require-hashes`, copy the
app, apply two patches.

| Input | What | From |
|---|---|---|
| `FROM` | `docker.io/rocm/pytorch:rocm7.2.1_ubuntu24.04_py3.12_pytorch_release_2.9.1`, the public base the runtime's torch links against: ROCm 7.2.1, Python 3.12.3, Ubuntu 24.04, as read in wm4's image | pinned by digest |
| `creative-apps/artifacts/world-runtime` | one tar: `/opt/venv`, `/opt/sglang-src`, `/opt/abot-world` (ABot-World `bb5303eb`), hk-dsl 0.9.24, without antlr4 | exported from wm4's serving image `sglang-radeon-abot@sha256:6adb0654b144977d682b944690b8b16b462030e75e9d07c7c9635d087836bb02` |
| `creative-apps/artifacts/world-hk-pin` | one tar: wm6's `hkcache-pin` (hk's GEMM decisions for the shard sizes, `WM6_HK_MIN_M=512`), without `rank*` | the pinned cache the running world-app uses |
| `wheels/antlr4_python3_runtime-4.9.3-py3-none-any.whl` | omegaconf's antlr4, which PyPI has only as an sdist | built once, below |
| `app/` | cr13's `world_app/` and page, wm2's `hk_route.py`, wm6's `ulysses.py` and `pin.py`, `start.sh` without the download and the seed copy | source |
| `kwin.patch` | wm4's window-key RoPE cache against Iris's `causal_model.py`, off unless `ABOT_KWIN_CACHE=1` | source |
| `t5-weights-only.patch` | Iris's `wan_wrapper.py:67` loads the T5 encoder with `weights_only=True` instead of `False` | source |

The tars are reproducible (below, "How the runtime was exported"): the same image gives the same sha256. On 12-08
each was made twice in a CPU-only Pod of that image on rc:

| Tar | sha256 | Size |
|---|---|---|
| `world-runtime.tar` (`-C / opt/venv opt/sglang-src opt/abot-world`, 85,492 entries, no antlr4) | `5a303e990f6c01023fc87b160cbff8fdace6149a3299b45d48cc3c6afd054d76` | 6,406,973,440 B |
| `world-hk-pin.tar` (`-C <hkcache-pin> .`) | `3ad3dc94c94adfa219350e70b96c8a8d301e553d2d7c95ba844f34a3b53b9d85` | 593,920 B |

In that image: torch `2.9.1+rocm7.2.1.gitff65f5bc`, `torch.version.hip` `7.2.53211-e1a6bc5663`, ROCm 7.2.1, hk-dsl
under `/opt/venv`. The base's own `/opt/venv` is removed before the runtime is unpacked.

The wheel: `pip wheel --no-deps --no-build-isolation --no-binary :all:` of
`antlr4-python3-runtime-4.9.3.tar.gz` (sha256 `f224469b4168294902bb1efa80a8bf7855f24c99aef99cbefc1bcd3cce77881b`, PyPI)
in a throwaway `python:3.12-slim` with `setuptools==69.5.1`, `wheel==0.43.0` and `SOURCE_DATE_EPOCH=0`. Two builds
gave the same file, sha256 `d2602315d7b74ccc7096d3be972280426f1bf5b701603092409fca2d29a21da2`. Its `setup.py` ran
there, never in this build.

## How the runtime was exported

The export script and sums are kept with the work report (`reports/cr29/artifacts/export.sh`, `SHA256SUMS`):

- source: a Pod of `sglang-radeon-abot@sha256:6adb0654b144977d682b944690b8b16b462030e75e9d07c7c9635d087836bb02`
  (the image the running world-app is built on), CPU only; hk-pin is the node's `/tmp/abot-world-wm6/hkcache-pin`
  mounted read-only at `/seed/hk`;
- `world-runtime.tar`: `tar --sort=name --mtime=@0 --owner=0 --group=0 --numeric-owner '--exclude=antlr4*'
  --exclude=__pycache__ -C / -cf - opt/venv opt/sglang-src opt/abot-world`, with the image's own `tar`;
- `world-hk-pin.tar`: the same flags, `-C /seed/hk --exclude='./rank*' -cf - .`;
- excluded: every path matching `antlr4*` (it comes from the wheel), every `__pycache__`, and hk-pin's per-rank
  copies `rank*`. Nothing else under the three directories is left out.

The build only unpacks the tars. The only other changes to their files are `kwin.patch` and `t5-weights-only.patch`,
applied with `patch`; nothing from `world_app`, ABot-World or SGLang runs.

## The four pickles in the checkpoint

Every one is opened by `torch.load` with `weights_only=True` (torch 2.9.1's default, or passed), and `smoke.sh` fails on
an explicit `weights_only=False`, `pickle.load(`, `pickle_module=` or numpy's `allow_pickle=True` under
`/opt/abot-world` and `/opt/world-app`, and on `weights_only=False`, `pickle_module=` or `allow_pickle=True` under
`/opt/sglang-src`. The T5 encoder was the one explicit
`weights_only=False` (`abot_world/iris/utils/wan_wrapper.py:67`), hence `t5-weights-only.patch`. Its `data.pkl`, read
on 12-08 from Hugging Face at `d2a58150` with HTTP range requests (LFS sha256 `7cace0da…fd81d`, as pinned on the model
store), names only `collections.OrderedDict`, `torch.BFloat16Storage` and `torch._utils._rebuild_tensor_v2`, and
torch 2.9.1's weights_only unpickler loads it (242 bf16 tensors), so the change doesn't refuse the real file.

## Pending

The image is built by the separate apps job of radeon-cloud-images#97 (no push credential in the build, pushes only
to `creative-apps/*`), not by `pr-check`/`release`; `release.py` rewrites only `rc-artifacts/`, so it can't build this
Dockerfile. rc-images pushes the two inputs as single-file images `creative-apps/artifacts/world-runtime` and
`creative-apps/artifacts/world-hk-pin`: we hand over the tars and sha256 in-cluster, rc-images checks and pushes them.
`world-runtime.tar` is remade for that in a Pod of the same image with the same command and must give the sum above.
Until then both carry zero digests in `COPY --from`. The build checks the tars against the sha256 above
(`WORLD_RUNTIME_SHA256`, `WORLD_HK_PIN_SHA256`), so a remade tar must match them byte for byte.

## Smoke

One W7900D can't hold the world, so the smoke checks the image: uid 10001, the GPU and GEMM speed, torch's version and HIP
version equal to wm4's image, the app's imports, antlr4 from the wheel (`INSTALLER` pip, `RECORD` present), the checkpoint link,
hk's decisions at `/opt/world-hk` and readable by uid 10001, and no `HF_ENDPOINT` or download in `start.sh`. The world itself (5 cards, the first
frame) is checked at install on rc.
