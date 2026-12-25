# Agents · image for agent pods that run no model

WorkBuddy Code uses the pinned Node 24 CLI in this image and the matching read-only
workspace runtime mounted by the Agents deployment. Verify the web smoke test and
approve this image by digest before enabling WorkBuddy. The base supervisor artifact
is unchanged for other agents.

Not a notebook image. Agents pods (Radeon-Cloud-Agents) run its command, the supervisor. It is the image of every agent
pod that does not serve a model itself: the model is a hosted API, or a model service in its own pod. The default user
is root, as in RCI's notebook images (owner decision 12-02): pods run as root with `allowPrivilegeEscalation: false` and
every capability dropped except the few the pod adds for sshd and the tools (see `deploy/direct/render.py`).

One image per mode and model (Radeon-Cloud-Agents issue #8). An Agents release names one image per key: this one under
`cpu`, and `images/agents-qwen38-flash-next` under `qwen38-flash-next`. Both hold the same Agents layer (the supervisor
and the five harnesses at fixed versions; `/opt/agents/versions.json` lists them); this one has no ROCm, no Strata, no
vLLM and no model files, so it is small and needs no GPU.

| Path | What |
|---|---|
| `/opt/agents/bin` | `claude`, `codex`, `opencode`, `dsh`, `codebuddy`, `rg` (first on `PATH`) |
| `/opt/agents/node24` | Node.js 24.11.1 for the harnesses |
| `/opt/agents/npm`, `/opt/agents/dsh`, `/opt/agents/workbuddy` | The harnesses, `npm ci` from `npm-agents.package-lock.json`, `npm-dsh.package-lock.json` and `npm-workbuddy.package-lock.json` |
| `/opt/agents/app`, `/opt/agents/venv` | The supervisor artifact (`rc-artifacts/agents-supervisor`) and its Python |

Base: `ubuntu:24.04` from Docker Hub, pinned by digest (mirrored to Harbor by the release tool like every Docker Hub
base). Ubuntu 24.04 because the supervisor's Python lock is made for its Python 3.12, as in the Qwen3.8 image.

Packages (Ubuntu archive): `python3`, `python3-venv`, `python3-pip`, `git`, `ripgrep`, `curl`, `wget`,
`ca-certificates`, `xz-utils`, `unzip`, `zip`, `jq`, `less`, `nano`, `procps`, `file`, `make`, `gcc`, `g++`, and
`openssh-server`. A modest set for an agent's shell; an agent is root in its pod and can `apt-get install` more.

The SSH server listens on `AGENTS_SSH_PORT=2222` (set in the image; the Agents side maps its Service port 22 to it);
the SSH user is `root` (key only: the supervisor writes `PermitRootLogin prohibit-password`).

Files shared with `images/agents-qwen38-flash-next`: `add_agents.sh`, `add_openssh.sh`, `add_packages.sh`, `fetch.py`
and the six `npm-*` files are the same in both folders, and so are the Dockerfile lines that pin the harness versions
and the supervisor artifact. `tools/release.py` sends one image folder as the build context, so the two images cannot
read one copy; `tools/check_agents_shared.py` (PR check) fails when the copies differ. Change both. Harness and
supervisor updates: see the README of `images/agents-qwen38-flash-next`.

What the smoke proves and does not: see the header of `smoke.sh`. `image.yaml` sets `smoke_gpu: false`: the smoke Job asks for no
GPU, skips the wait for a GPU smoke slot and is labelled `radeon-cloud-images/kind=smoke-cpu`, so it is not counted
against the GPU smokes' cap either.
