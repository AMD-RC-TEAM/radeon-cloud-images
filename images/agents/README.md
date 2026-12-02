# Agents · workspace image of one Radeon Cloud Agents release

Not a notebook image. Agents pods (Radeon-Cloud-Agents, `api/launchers.py`) run its command, the supervisor, as UID 1000
with every capability dropped. One image is one release: the supervisor, the four harnesses at fixed versions and both
model servers. `/opt/agents/versions.json` lists the versions.

| Path | What |
|---|---|
| `/opt/b0/current` → `/opt/b0/v3.6` | Strata engine bundle b0-1x-v3.6.2 (`run.sh`, `bin/strata`); `/opt/b0/libs.before` = the libraries it loads |
| `/opt/strata/control`, `/opt/strata/venv` | Strata's OpenAI server and its Python |
| `/opt/vllm` | vLLM 0.33.0 (ROCm 7.2 wheels from wheels.vllm.ai) in its own venv; `vllm`, `hf` |
| `/opt/agents/bin` | `claude`, `codex`, `opencode`, `dsh`, `rg`, and `vllm`, `hf` linked from `/opt/vllm` (first on `PATH`) |
| `/opt/agents/node24` | Node.js 24.11.1 for the harnesses |
| `/opt/agents/app`, `/opt/agents/venv` | The supervisor artifact (`rc-artifacts/agents-supervisor`) and its Python |

Base: `rocm/dev-ubuntu-24.04:7.2.1-complete`, the same as `images/strata-qwen38`. Strata needs glibc 2.38 and is built
against ROCm 7.2.1, so it cannot run on the vLLM image (Ubuntu 22.04, glibc 2.35, ROCm 7.2.3). vLLM's wheels were built
against ROCm 7.2.3 and run here on 7.2.1 (same library sonames); the smoke runs a GEMM and a real `vllm serve`.

Settings the Agents side uses: `vllm serve` is `/opt/agents/bin/vllm` → `/opt/vllm/bin/vllm` (the supervisor's default
`["vllm", "serve"]` finds it; or set `AGENTS_VLLM_COMMAND=/opt/vllm/bin/vllm serve`). The SSH server listens on
`AGENTS_SSH_PORT=2222` (set in the image: a process without capabilities cannot bind port 22); the SSH user is `agent`.

What the smoke proves and does not: see the header of `smoke.sh`. Strata never loads its model in CI (76 GB). Before a
release is chosen in `/agents-admin`, start one Local AI agent with Qwen3.8-Flash-Next on a W7900D node and get one answer.
