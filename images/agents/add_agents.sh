#!/bin/sh
# The Agents side of the image, in /opt/agents (the paths the supervisor and Radeon-Cloud-Agents' deploy/direct/render.py
# already use):
#   /opt/agents/node24       Node.js (sha256-checked); every harness runs on it
#   /opt/agents/npm, /dsh    Claude Code, Codex, OpenCode and DeepSeek Harness at the pinned versions (npm installs)
#   /opt/agents/bin          claude, codex, opencode, dsh, rg, and vllm / hf from /opt/vllm (the supervisor puts this
#                            folder first on its children's PATH, so its default `vllm serve` / `hf download` find them)
#   /opt/agents/app          the supervisor artifact (src/radeon_agents, web/, requirements.lock, release.json)
#   /opt/agents/venv         the supervisor's own Python, from the artifact's lock (--no-deps), with a .pth to app/src
#   /opt/agents/versions.json  the versions of this release (read by the smoke and by operators)
# Build args: the harness versions, NODE_SHA256, NPM_REGISTRY, NODE_MIRROR, SUPERVISOR_SHA256.
set -eu
: "${CLAUDE_VERSION:?}" "${CODEX_VERSION:?}" "${OPENCODE_VERSION:?}" "${DSH_VERSION:?}" "${NODE_VERSION:?}"
: "${NODE_SHA256:?}" "${NPM_REGISTRY:?}" "${SUPERVISOR_SHA256:?}"
R=/tmp/rc
T=/opt/agents
mkdir -p $T/bin
export HOME=/tmp/rc/home npm_config_cache=/tmp/rc/npm-cache npm_config_update_notifier=false
mkdir -p "$HOME"

# Node.js, then the four harnesses with its npm.
NODE=node-v${NODE_VERSION}-linux-x64.tar.xz
python3 $R/fetch.py file "$NODE_SHA256" "$R/$NODE" ${NODE_MIRROR:+"${NODE_MIRROR%/}/v${NODE_VERSION}/$NODE"} \
    "https://nodejs.org/dist/v${NODE_VERSION}/$NODE"
tar -xJf "$R/$NODE" --no-same-owner -C $T && mv "$T/node-v${NODE_VERSION}-linux-x64" $T/node24
export PATH=$T/node24/bin:$PATH
npm install --prefix $T/npm --registry "$NPM_REGISTRY" --no-audit --no-fund \
    "@anthropic-ai/claude-code@${CLAUDE_VERSION}" "@openai/codex@${CODEX_VERSION}" "opencode-ai@${OPENCODE_VERSION}"
npm install --prefix $T/dsh --registry "$NPM_REGISTRY" --no-audit --no-fund "@deepseek-ai/dsh@${DSH_VERSION}"
for a in claude codex opencode; do
    printf '#!/bin/sh\nPATH=/opt/agents/node24/bin:$PATH exec /opt/agents/npm/node_modules/.bin/%s "$@"\n' $a > $T/bin/$a
done
printf '#!/bin/sh\nPATH=/opt/agents/node24/bin:$PATH exec /opt/agents/dsh/node_modules/.bin/dsh "$@"\n' > $T/bin/dsh
ln -sfn /usr/bin/rg $T/bin/rg
ln -sfn /opt/vllm/bin/vllm $T/bin/vllm
ln -sfn /opt/vllm/bin/hf $T/bin/hf

# The supervisor: its artifact (sha256-checked), its venv from the artifact's lock, and app/src on that venv's path.
cd $R
echo "${SUPERVISOR_SHA256}  supervisor.tar" | sha256sum -c -
mkdir -p $T/app && tar -xf supervisor.tar --no-same-owner -C $T/app
python3 -m venv $T/venv
$T/venv/bin/pip install --no-cache-dir --no-deps -r $T/app/requirements.lock
$T/venv/bin/pip check
echo /opt/agents/app/src > "$($T/venv/bin/python -c "import sysconfig; print(sysconfig.get_paths()['purelib'])")/radeon-agents.pth"
$T/venv/bin/python -m compileall -q $T/app/src
$T/venv/bin/python -c "import radeon_agents.supervisor.main, radeon_agents.supervisor.ssh"

python3 - "$T/versions.json" "$T/app/release.json" <<'PY'
import json, os, sys
release = json.load(open(sys.argv[2]))
v = {k: os.environ[e] for k, e in (("claude", "CLAUDE_VERSION"), ("codex", "CODEX_VERSION"), ("opencode", "OPENCODE_VERSION"),
                                    ("dsh", "DSH_VERSION"), ("node", "NODE_VERSION"))}
v["supervisor"] = {"version": release["version"], "commit": release["commit"]}
json.dump(v, open(sys.argv[1], "w"), indent=1)
PY
chown -R root:root $T
chmod -R a+rX,go-w $T
chmod 0755 $T/bin/claude $T/bin/codex $T/bin/opencode $T/bin/dsh
for a in claude codex opencode dsh; do $T/bin/$a --version; done
rm -rf $R/home $R/npm-cache "$R/$NODE"
cat $T/versions.json
