#!/bin/sh
# The Agents side of an Agents image (the same file in images/agents-cpu and images/agents-qwen38-flash-next; keep them
# identical, tools/check_agents_shared.py checks), in /opt/agents (the paths the supervisor and Radeon-Cloud-Agents' deploy/direct/render.py
# already use):
#   /opt/agents/node24       Node.js (sha256-checked); every harness runs on it
#   /opt/agents/npm, /dsh    Claude Code, Codex, OpenCode, WorkBuddy Code and DeepSeek Harness (npm ci from npm-agents.*, npm-dsh.* lockfiles)
#   /opt/agents/bin          claude, codex, opencode, dsh, codebuddy, rg (the supervisor puts this folder first on its children's PATH)
#   /opt/agents/app          the supervisor artifact (src/radeon_agents, web/, requirements.lock, release.json)
#   /opt/agents/venv         the supervisor's own Python, from the artifact's lock (--no-deps), with a .pth to app/src
#   /opt/agents/versions.json  the versions of this release (read by the smoke and by operators)
# Build args: the harness versions, NODE_SHA256, NPM_REGISTRY, NODE_MIRROR, SUPERVISOR_SHA256.
set -eu
: "${CLAUDE_VERSION:?}" "${CODEX_VERSION:?}" "${OPENCODE_VERSION:?}" "${DSH_VERSION:?}" "${CODEBUDDY_VERSION:?}" "${NODE_VERSION:?}"
: "${NODE_SHA256:?}" "${NPM_REGISTRY:?}" "${SUPERVISOR_SHA256:?}"
R=/tmp/rc
T=/opt/agents
mkdir -p $T/bin
export HOME=/tmp/rc/home npm_config_cache=/tmp/rc/npm-cache npm_config_update_notifier=false
mkdir -p "$HOME"

# Node.js, then the five harnesses with its npm.
NODE=node-v${NODE_VERSION}-linux-x64.tar.xz
python3 $R/fetch.py file "$NODE_SHA256" "$R/$NODE" ${NODE_MIRROR:+"${NODE_MIRROR%/}/v${NODE_VERSION}/$NODE"} \
    "https://nodejs.org/dist/v${NODE_VERSION}/$NODE"
tar -xJf "$R/$NODE" --no-same-owner -C $T && mv "$T/node-v${NODE_VERSION}-linux-x64" $T/node24
export PATH=$T/node24/bin:$PATH
# npm ci from the committed lockfiles (npm-agents.package*.json, npm-dsh.package*.json; flat files because
# tools/release.py sends only the files of the image folder, not subfolders): every package at a fixed version and integrity hash,
# resolved against the registry the build uses (registry.npmmirror.com). The pinned versions must match the build args.
# Install scripts run: they only pick the platform binary out of an optional package from the same registry
# (claude-code, opencode-ai, koffi), restore an executable bit (node-pty, dsh-subprocess-local) or check versions.
python3 - "$R" <<'PY'
import json, os, sys
r = sys.argv[1]
want = {"npm-agents": {"@anthropic-ai/claude-code": os.environ["CLAUDE_VERSION"], "@openai/codex": os.environ["CODEX_VERSION"],
                       "opencode-ai": os.environ["OPENCODE_VERSION"]},
        "npm-workbuddy": {"@tencent-ai/codebuddy-code": os.environ["CODEBUDDY_VERSION"]},
        "npm-dsh": {"@deepseek-ai/dsh": os.environ["DSH_VERSION"]}}
for folder, pins in want.items():
    lock = json.load(open(os.path.join(r, folder + ".package-lock.json")))["packages"]
    for name, version in pins.items():
        assert lock["node_modules/" + name]["version"] == version, f"{folder}: {name} is not {version} in the lockfile"
PY
mkdir -p $T/npm $T/dsh $T/workbuddy
cp $R/npm-workbuddy.package.json $T/workbuddy/package.json
cp $R/npm-workbuddy.package-lock.json $T/workbuddy/package-lock.json
(cd $T/workbuddy && npm ci --ignore-scripts --no-audit --no-fund --registry "$NPM_REGISTRY")
cp $R/npm-agents.package.json $T/npm/package.json && cp $R/npm-agents.package-lock.json $T/npm/package-lock.json
cp $R/npm-dsh.package.json $T/dsh/package.json && cp $R/npm-dsh.package-lock.json $T/dsh/package-lock.json
(cd $T/npm && npm ci --no-audit --no-fund --registry "$NPM_REGISTRY")
(cd $T/dsh && npm ci --no-audit --no-fund --registry "$NPM_REGISTRY")
for a in claude codex opencode; do
    printf '#!/bin/sh\nPATH=/opt/agents/node24/bin:$PATH exec /opt/agents/npm/node_modules/.bin/%s "$@"\n' $a > $T/bin/$a
done
printf '#!/bin/sh\nPATH=/opt/agents/node24/bin:$PATH exec /opt/agents/dsh/node_modules/.bin/dsh "$@"\n' > $T/bin/dsh
printf '#!/bin/sh\nPATH=/opt/agents/node24/bin:$PATH exec /opt/agents/workbuddy/node_modules/.bin/codebuddy "$@"\n' > $T/bin/codebuddy
ln -sfn /usr/bin/rg $T/bin/rg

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
                                    ("codebuddy", "CODEBUDDY_VERSION"), ("dsh", "DSH_VERSION"), ("node", "NODE_VERSION"))}
v["supervisor"] = {"version": release["version"], "commit": release["commit"]}
json.dump(v, open(sys.argv[1], "w"), indent=1)
PY
chown -R root:root $T
chmod -R a+rX,go-w $T
chmod 0755 $T/bin/claude $T/bin/codex $T/bin/opencode $T/bin/dsh $T/bin/codebuddy
for a in claude codex opencode dsh codebuddy; do $T/bin/$a --version; done
rm -rf $R/home $R/npm-cache "$R/$NODE"
cat $T/versions.json
