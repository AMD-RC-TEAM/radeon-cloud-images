# Agents · workspace image of one Radeon Cloud Agents release

Not a notebook image. Agents pods (Radeon-Cloud-Agents) run its command, the supervisor. The default user is root, as in
RCI's notebook images (owner decision 12-02): pods run as root with `allowPrivilegeEscalation: false` and every
capability dropped except the few the pod adds for sshd and the tools (see `deploy/direct/render.py`). One image is one release: the supervisor, the four harnesses at fixed versions and both
model servers. `/opt/agents/versions.json` lists the versions.

| Path | What |
|---|---|
| `/opt/b0/current` → `/opt/b0/v3.6` | Strata engine bundle b0-1x-v3.6.2 (`run.sh`, `bin/strata`); `/opt/b0/libs.before` = the libraries it loads |
| `/opt/strata/control`, `/opt/strata/venv` | Strata's OpenAI server and its Python |
| `/opt/strata/gguf-py` | llama.cpp's gguf-py at the commit Strata's setup pins (`STRATA_GGUF_PY`), for the bundle's tools that make the model files below; `/opt/strata/gguf-py.commit` records that commit |
| `/opt/strata/models/qwen38-flash-next/` | The files strata serves Qwen3.8-Flash-Next from beside the GGUF: the pack, the MTP draft layer, `expert-profile.bin`, `draft-vocab.bin`, `hipblaslt-tuning.txt` (16 files, 2.4 GB, production's own; Harbor build input `rc-artifacts/strata-model-files`), with `SHA256SUMS` and `gguf.txt`, the GGUF shards they were made from. The Agents supervisor links them next to a GGUF that matches that list; no machine builds them |
| `/opt/vllm` | vLLM 0.33.0 (ROCm 7.2 wheels from wheels.vllm.ai) in its own venv; `vllm`, `hf` |
| `/opt/agents/bin` | `claude`, `codex`, `opencode`, `dsh`, `rg`, and `vllm`, `hf` linked from `/opt/vllm` (first on `PATH`) |
| `/opt/agents/node24` | Node.js 24.11.1 for the harnesses |
| `/opt/agents/npm`, `/opt/agents/dsh` | The harnesses, `npm ci` from `npm-agents.package-lock.json` and `npm-dsh.package-lock.json` |
| `/opt/agents/app`, `/opt/agents/venv` | The supervisor artifact (`rc-artifacts/agents-supervisor`) and its Python |

Base: `rocm/dev-ubuntu-24.04:7.2.1-complete`, the same as `images/strata-qwen38`. Strata needs glibc 2.38 and is built
against ROCm 7.2.1, so it cannot run on the vLLM image (Ubuntu 22.04, glibc 2.35, ROCm 7.2.3). vLLM's wheels were built
against ROCm 7.2.3 and run here on 7.2.1 (same library sonames); the smoke runs a GEMM and a real `vllm serve`.

Settings the Agents side uses: `vllm serve` is `/opt/agents/bin/vllm` → `/opt/vllm/bin/vllm` (the supervisor's default
`["vllm", "serve"]` finds it; or set `AGENTS_VLLM_COMMAND=/opt/vllm/bin/vllm serve`). The SSH server listens on
`AGENTS_SSH_PORT=2222` (set in the image; the Agents side maps its Service port 22 to it); the SSH user is `root`
(key only: the supervisor writes `PermitRootLogin prohibit-password`).

Harness updates: change the version in `npm-*.package.json` and the build arg, then regenerate the lockfile with Node.js
24.11.1's npm against the registry the build uses, so `resolved` and `integrity` match what the build fetches:
`npm install --package-lock-only --ignore-scripts --registry https://registry.npmmirror.com` in a folder holding the
package.json (renamed back from `npm-*.package.json`). npmmirror follows npmjs within minutes, so a version published
just now may be missing there for a short while. The install scripts only pick a platform binary from an optional
package of the same registry; none downloads from elsewhere.

What the smoke proves and does not: see the header of `smoke.sh`. Strata never loads its model in CI (76 GB). Before a
release is chosen in `/agents-admin`, start one Local AI agent with Qwen3.8-Flash-Next on a W7900D node and get one answer.
