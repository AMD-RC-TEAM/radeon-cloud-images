# world

Creative Factory's world app (`/apps/world/`, vivienfanghuagood/minimax-h3-gateway#110): ABot-World 0.5 Iris on
5 x W7900D, the code of the world-app that runs today (`radeon-cloud-global/world-app@sha256:708d14f3…`, built by hand
with Kaniko) rebuilt the way this repository builds. Creative Factory deploys `rc/world@<digest>` in `creative-apps`
(video-factory-backend `deploy/apps/world.yaml`) with the weights read-only from the model store
(radeon-cloud-model-serving `ingest/models/abot-world.json`).

## What the build does

It runs no app code and nothing from its inputs (radeon-cloud-images#101, a–e). With the base's own `/usr/bin` tools
only, it checks each input's sha256 and the sha256 of its member list, refuses any member outside the input's
directories (`members.py`, below), unpacks it, unpacks one pinned wheel with the base's `python3.12 -m zipfile` (no
pip), copies the app and applies two patches. The PATH of every `RUN`, the one `release.py` adds included, has no
`/opt/venv/bin` and has the base's `/opt/rocm/bin` last; `start.sh` puts `/opt/venv/bin` first for the app.

| Input | What | From |
|---|---|---|
| `FROM` | `docker.io/rocm/pytorch:rocm7.2.1_ubuntu24.04_py3.12_pytorch_release_2.9.1`, the public base the runtime's torch links against: ROCm 7.2.1, Python 3.12.3, Ubuntu 24.04, as read in wm4's image | pinned by digest |
| `rc-artifacts/world-runtime` | one tar: `/opt/venv`, `/opt/sglang-src`, `/opt/abot-world` (ABot-World `bb5303eb`), hk-dsl 0.9.24, without antlr4 | exported from wm4's serving image `sglang-radeon-abot@sha256:6adb0654b144977d682b944690b8b16b462030e75e9d07c7c9635d087836bb02` |
| `rc-artifacts/world-hk-pin` | one tar: wm6's `hkcache-pin` (hk's GEMM decisions for the shard sizes, `WM6_HK_MIN_M=512`), without `rank*` | the pinned cache the running world-app uses |
| `wheels/antlr4_python3_runtime-4.9.3-py3-none-any.whl` | omegaconf's antlr4, which PyPI has only as an sdist | built once, below; unpacked without pip, `INSTALLER` is `zipfile` |
| `app/` | cr13's `world_app/` and page, wm2's `hk_route.py`, wm6's `ulysses.py` and `pin.py`, `start.sh` without the download and the seed copy; generation runs `WORLD_AHEAD` segments ahead of the page (default 3), counting the clips the page reports it holds (`held`); a segments call is held until a clip is ready and answers every ready one with the clip's bytes (the page fetches a clip, three at a time, only when they are missing); the page starts (and restarts after running dry) with two clips in hand, plays at 0.9× with under one waiting, 1.05× with over three and 1.15× with over four, and sends its stalls and its `open_ms`, `first_ms` and `prompt_ms` with the next call, which world logs as `page clips … stalls … stall …ms`; clips are fragmented MP4 whose size `WORLD_CLIP_WIDTH`, `WORLD_CLIP_CRF` and `WORLD_CLIP_MAXRATE` (kbit/s) bound, since the link to the page carries about 150 KB/s per connection; the page uploads the first frame at about 100 KB (1280 wide, WebP 0.55, or JPEG 0.45 where the browser has no WebP encoder) and its preview comes back as a 640-wide JPEG at q70; the page steers with a keypad, W/A/S/D to move and ↑/↓/←/→ for the camera (Iris's I/K/J/L) plus stop, on screen or from the keyboard: a press holds its key from the next block on, at most one to move and one for the camera, and goes out as `{"kind": "keys", "keys": [...]}`, which world sets as the held keys as it is (the text kinds still work for older pages); and with `WORLD_PAGE_MSE=1` a browser with MediaSource appends them to one `<video>` (others play them on two alternating ones, as without it); clips play at `WORLD_CLIP_FPS`, which should sit just under the generation rate; there is one world at a time, so it ends when the page closes, `WORLD_IDLE_SECONDS` after the page's last request (default 90) and `WORLD_SESSION_SECONDS` after it starts (default 60), paused or not | source |
| `test_world.py` | the app's CPU tests (`python3 -I images/world/test_world.py`; the server tests need fastapi, httpx and pillow); not in the image | source |
| `kwin.patch` | wm4's window-key RoPE cache against Iris's `causal_model.py`, off unless `ABOT_KWIN_CACHE=1` | source |
| `app/wm7/`, `app/world_app/tuning.py`, `nosync.patch` | wm7's faster settings (its B124, 17 FPS on the same 4 + 1 cards), each off unless its variable is set, so unsetting them goes back to wm6's settings: `WORLD_DENOISING_STEPS` and `WORLD_VAE_TYPE` (Iris's `denoising_step_list` and `vae_type`, e.g. `1000,667,333` and `taew2_2`), `WM7_SKIP_CTX`, `WM7_NOSYNC` (with `nosync.patch` against `attention.py` and `causal_model.py`), `WM7_A2A_OVERLAP`, `WM7_QKV` (`start.sh` then has hk time the fused 9216×3072 shape once, `wm7/pin.py`), `WM7_ADAPTER_CACHE`, `WM7_DECODE_SCRUB` and `WM7_DECODE_HKDIR` (`tuning.py` says what each does); `WORLD_DENOISING_STEPS`, `WORLD_VAE_TYPE` and `WM7_SKIP_CTX` change the picture | source |
| `t5-weights-only.patch` | Iris's `wan_wrapper.py:67` loads the T5 encoder with `weights_only=True` instead of `False` | source |
| `sglang-radeon-abot.Dockerfile` | not built here: the Dockerfile of the image the runtime is exported from (below) | record |
| `members.py` | the member check of both tars, run by the base's `/usr/bin/python3.12 -I -S` before unpacking; `test_members.py` tests it (`python3 -I images/world/test_members.py`, needs GNU tar) | source |

The tars are reproducible (below, "How the runtime was exported"): the same image gives the same sha256. On 12-08
each was made twice in a CPU-only Pod of that image on rc:

| Tar | sha256 | Size |
|---|---|---|
| `world-runtime.tar` (`-C / opt/venv opt/sglang-src opt/abot-world`, 85,492 entries, no antlr4) | `5a303e990f6c01023fc87b160cbff8fdace6149a3299b45d48cc3c6afd054d76` | 6,406,973,440 B |
| `world-hk-pin.tar` (`-C <hkcache-pin> .`, 101 entries) | `3ad3dc94c94adfa219350e70b96c8a8d301e553d2d7c95ba844f34a3b53b9d85` | 593,920 B |

## Member lists

Before unpacking, the build lists each tar with the base's own tar, `LC_ALL=C TZ=UTC tar --numeric-owner --utc -tvf`
(GNU tar 1.35), checks the listing's sha256 (`WORLD_RUNTIME_MEMBERS_SHA256`, `WORLD_HK_PIN_MEMBERS_SHA256`) and runs
`members.py` on it. The listings stay in the image, `/usr/share/world/*.members`, as the inventory of what came in.
`members.py` refuses the tar unless every entry is a file, directory, symlink or hard link, without setuid/setgid; its
name is relative, without `..`, listed once, not under a symlink of the tar, and inside the input's directories
(`/opt/venv`, `/opt/sglang-src`, `/opt/abot-world`; hk-pin: `/opt/world-hk`); every symlink resolves inside them,
following the tar's own symlinks as the kernel does; every hard link names an earlier regular file. The one symlink
allowed out is the venv's interpreter, `/opt/venv/bin/python3.12 -> /usr/bin/python3.12`, the base's python (the
venv was made with `python3.12 -m venv`). `world-runtime.tar` also must not list anything named antlr4.
So that the listing and the extraction agree on every name, `members.py` also refuses ` -> ` or ` link to ` anywhere
but between a link's name and its target, and any backslash in a name or target other than the escapes GNU tar's
listing writes: `\\`, `\n` and the other C letters, or three octal digits of a byte that is not printable ASCII
(9,327 of torch's aotriton files are named with `＊`, listed as `\357\274\212`). With those, `/`, `.` and the arrows
only ever appear as themselves, and two names are equal in the listing exactly when they are equal in the tar.

| Listing | sha256 |
|---|---|
| `world-hk-pin.members` | `11f434c1b5c0493e4d0fff1fd47733f7cc65399752e2fe75b542bf9591465c2f` (made from the tar above, which passes `members.py`) |
| `world-runtime.members` | `39560336bff707ac7c1a7c702ccef4512951c9213faa33e25db6c705fac9f81b` (listed by rc-images from the tar they remade, 85,492 members) |

In that image: torch `2.9.1+rocm7.2.1.gitff65f5bc`, `torch.version.hip` `7.2.53211-e1a6bc5663`, ROCm 7.2.1, hk-dsl
under `/opt/venv`. The base's own `/opt/venv` is removed before the runtime is unpacked.

The wheel: `pip wheel --no-deps --no-build-isolation --no-binary :all:` of
`antlr4-python3-runtime-4.9.3.tar.gz` (sha256 `f224469b4168294902bb1efa80a8bf7855f24c99aef99cbefc1bcd3cce77881b`, PyPI)
in a throwaway `python:3.12-slim` with `setuptools==69.5.1`, `wheel==0.43.0` and `SOURCE_DATE_EPOCH=0`. Two builds
gave the same file, sha256 `d2602315d7b74ccc7096d3be972280426f1bf5b701603092409fca2d29a21da2`. Its `setup.py` ran
there, never in this build.

## Where the runtime comes from

`sglang-radeon-abot@sha256:6adb0654b144977d682b944690b8b16b462030e75e9d07c7c9635d087836bb02`
(`radeon-cloud-global/sglang-radeon-abot:bb5303eb-a957b789`) was built and pushed on 2026-12-02 by Feng Haodian's
h3gw work item wm4 (Feng approved the push), with Kaniko in a Pod `minimax-h3/wm4-build` on rc, from the Dockerfile
kept here as `sglang-radeon-abot.Dockerfile` (not used by this build): the file built, sha256
`c86cec58e0e9ad85041d2c8c0db97087eb94d37c11e2c56e085284da193912c7`, with the registry address in `ARG BASE` written
`<pull registry>`. In minimax-h3-gateway it
is `deploy/wuxi/images/sglang-radeon-abot/Dockerfile` at commit `979c0e2` (branch `plan/wm4`, not pushed), which
differs from it only in comments. It is `sglang-radeon@sha256:a957b789094ea03eeff1ca2338c5aa67a5c209e6bea7f15c6f59907f34f052ae`
with its 19 layers unchanged plus one layer (16,895,181 B): ABot-World `bb5303eb` (tar sha256 `2f6275b6…`), two patches
on SGLang and ABot-World, and omegaconf 2.3.0, ftfy 6.3.1, accelerate 1.13.0 and antlr4 4.9.3 installed with
`pip --no-deps --no-index` from sha256-pinned files (antlr4 is left out of world-runtime, step 3 replaces it).
`sglang-radeon@a957b789` is the hk-dsl 0.9.24 serving image h3gw pins for Qwen-Image 2.1 on rc (h3gw#87, 2026-11-19,
"e9c8365e + hk layer"); its own build record is h3gw's, not in this repository. Rebuilding the runtime from source
here is a tracked follow-up (radeon-cloud-images#101, e), not done yet.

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

## Build and inputs

The image goes through `pr-check`/`release` as `rc/world`, with code-owner review (radeon-cloud-images#101).
`release.py` points `rc-artifacts/` at Harbor; rc-images checks the sha256 and pushes the two inputs as single-file
images. `rc-artifacts/world-runtime@sha256:7f1d9dc2…98ebdc` (tag `world-6adb0654`) is pushed: rc-images remade the tar
from the same image with the same command, got the sum above and listed it as the build does.
`rc-artifacts/world-hk-pin@sha256:f7780fcf…63bd60` (tag `world-hk-pin-cr29`) is pushed: rc-images took the tar over
in-cluster, checked its sum and its listing (`11f434c1…`) and ran `members.py` on it (101 members) before the push.

`release.py` builds from everything in the image directory, subdirectories included (`app/`, `wheels/`); until this
image it sent only the top-level files, and the context of every other image is unchanged.

## Smoke

One W7900D can't hold the world, so the smoke checks the image: uid 10001, the GPU and GEMM speed, torch's version and HIP
version equal to wm4's image, the app's imports, antlr4 from the wheel (`INSTALLER` zipfile, `RECORD` present), no `/opt/venv/bin` in the image's PATH, the member lists in `/usr/share/world`, the checkpoint link,
hk's decisions at `/opt/world-hk` and readable by uid 10001, `HF_HUB_OFFLINE=1`, and no `HF_ENDPOINT` or download in `start.sh` or
the app's Python. The smoke Job sets `HF_ENDPOINT` for every image, so the smoke can't read the image's own from the environment; the
Dockerfile sets none. The world itself (5 cards, the first
frame) is checked at install on rc.
