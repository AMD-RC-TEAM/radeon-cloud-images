# Agents · Qwen3.8-Flash-Next (Strata) image of a Radeon Cloud Agents release

WorkBuddy Code uses the pinned Node 24 CLI in this image and the matching read-only
workspace runtime mounted by the Agents deployment. Verify the web smoke test and
approve this image by digest before enabling WorkBuddy. The base supervisor artifact
is unchanged for other agents.

Not a notebook image. Agents pods (Radeon-Cloud-Agents) run its command, the supervisor; the model alone is served with
`python -m radeon_agents.supervisor.strata_serve`. The default user is root, as in RCI's notebook images (owner decision
12-02): pods run as root with `allowPrivilegeEscalation: false` and every capability dropped except the few the pod adds
for sshd and the tools (see `deploy/direct/render.py`).

One image per model (Radeon-Cloud-Agents issue #8). An Agents release names one image per key: this one under
`qwen38-flash-next` (the `image` of the model in the Agents catalog) and `images/agents-cpu` under `cpu`. It holds
Strata with the model's prepared files, and the same Agents layer as `agents-cpu`: the supervisor and the five harnesses
at fixed versions. `/opt/agents/versions.json` lists the versions. It replaces `images/agents` (`rc/agents`), which also
held vLLM for Qwen3-14B; there is no vLLM here.

| Path | What |
|---|---|
| `/opt/b0/current` → `/opt/b0/v3.6` | Strata engine bundle b0-1x-v3.6.2 (`run.sh`, `bin/strata`); `/opt/b0/libs.before` = the libraries it loads |
| `/opt/strata/control`, `/opt/strata/venv` | Strata's OpenAI server and its Python |
| `/opt/strata/gguf-py` | llama.cpp's gguf-py at the commit Strata's setup pins (`STRATA_GGUF_PY`), for the bundle's tools that make the model files below; `/opt/strata/gguf-py.commit` records that commit |
| `/opt/strata/models/qwen38-flash-next/` | The files strata serves Qwen3.8-Flash-Next from beside the GGUF: the pack, the MTP draft layer, `expert-profile.bin`, `draft-vocab.bin`, `hipblaslt-tuning.txt` (16 files, 2.4 GB, production's own; Harbor build input `rc-artifacts/strata-model-files`), with `SHA256SUMS` and `gguf.txt`, the GGUF shards they were made from. The Agents supervisor links them next to a GGUF that matches that list; no machine builds them |
| `/opt/agents/bin` | `claude`, `codex`, `opencode`, `dsh`, `codebuddy`, `rg` (first on `PATH`) |
| `/opt/agents/node24` | Node.js 24.11.1 for the harnesses |
| `/opt/agents/npm`, `/opt/agents/dsh`, `/opt/agents/workbuddy` | The harnesses, `npm ci` from `npm-agents.package-lock.json`, `npm-dsh.package-lock.json` and `npm-workbuddy.package-lock.json` |
| `/opt/agents/app`, `/opt/agents/venv` | The supervisor artifact (`rc-artifacts/agents-supervisor`) and its Python |

Base: `rocm/dev-ubuntu-24.04:7.2.1-complete`, the same as `images/strata-qwen38`: Strata needs glibc 2.38 and is built
against ROCm 7.2.1. The build's last step and the smoke check that the Agents layer left every library strata loads
unchanged (`/opt/b0/libs.before`: path and sha256).

Settings the Agents side uses: the supervisor starts `/opt/b0/current/run.sh` from its own copy of the bundle folder,
with the slots and the context of the Agents catalog written into the copy (`strata_serve`; `/opt/b0` is never
changed). The SSH server listens on `AGENTS_SSH_PORT=2222` (set in the image; the Agents side maps its Service port 22
to it); the SSH user is `root` (key only: the supervisor writes `PermitRootLogin prohibit-password`).

Files shared with `images/agents-cpu`: `add_agents.sh`, `add_openssh.sh`, `add_packages.sh`, `fetch.py` and the four
`npm-*` files are the same in both folders. `tools/release.py` sends one image folder as the build context, so the two
images cannot read one copy; `tools/check_agents_shared.py` (PR check) fails when the copies differ. Change both.

Supervisor update: build the artifact in Radeon-Cloud-Agents (`deploy/artifact/build.py`), push it to Harbor as
`rc-artifacts/agents-supervisor`, then change the digest in the `COPY --from=rc-artifacts/agents-supervisor@sha256:...`
line, `SUPERVISOR_SHA256` and the "Current:" comment in both Dockerfiles.

Harness updates: change the version in `npm-*.package.json` and the build arg (both images), then regenerate the lockfile with Node.js
24.11.1's npm against the registry the build uses, so `resolved` and `integrity` match what the build fetches:
`npm install --package-lock-only --ignore-scripts --registry https://registry.npmmirror.com` in a folder holding the
package.json (renamed back from `npm-*.package.json`). npmmirror follows npmjs within minutes, so a version published
just now may be missing there for a short while. The install scripts only pick a platform binary from an optional
package of the same registry; none downloads from elsewhere.

What the smoke proves and does not: see the header of `smoke.sh`. Strata never loads its model in CI (76 GB). Before a
release is chosen in `/agents-admin`, start one Local AI agent with Qwen3.8-Flash-Next on a W7900D node and get one answer.
