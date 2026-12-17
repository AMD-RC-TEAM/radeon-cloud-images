#!/bin/bash
# Smoke for the agents-cpu image. Everything runs as root, the image's default user and the user Agents pods run as
# (owner decision 12-02). Any failed step fails the smoke. The image needs no GPU and uses none: image.yaml
# `smoke_gpu: false`, so the smoke Job asks for none.
# What it proves: the image holds no model server (no ROCm, Strata, vLLM or model files); the harnesses are at their
# pinned versions; the tools of an agent's shell are there; nothing under /opt is world-writable; the supervisor imports,
# refuses to start without settings, and its SSH server on port 2222 takes a key for root.
# What it does not: no agent is started against a model (that needs the Agents side and a model endpoint).
set -euo pipefail
. "$(dirname "$0")/smoke_lib.sh"
openssh_baked
no_in_image_welcome
test "$(id -u)" = 0 || { echo "FAIL: the smoke must run as the image's default user, root"; exit 1; }
for c in mkfs.ext4 losetup findmnt truncate mount umount; do
  command -v "$c" >/dev/null || { echo "FAIL: $c is not in the image (the temporary disk needs it)"; exit 1; }
done
t=$(mktemp -d)

# ---- 1. No model server ----
for p in /opt/rocm /opt/b0 /opt/strata /opt/vllm; do
  [ ! -e "$p" ] || { echo "FAIL: $p is in the image"; exit 1; }
done
for c in vllm rocminfo; do
  ! command -v "$c" >/dev/null 2>&1 || { echo "FAIL: $c is in the image"; exit 1; }
done
echo "no model server: no /opt/rocm, /opt/b0, /opt/strata, /opt/vllm"

# ---- 2. Harnesses and tools ----
for a in claude codex opencode dsh codebuddy; do
  want=$(python3 -c 'import json,sys; print(json.load(open("/opt/agents/versions.json"))[sys.argv[1]])' "$a")
  got=$(timeout 120 "/opt/agents/bin/$a" --version 2>&1) || { echo "$got"; echo "FAIL: $a --version"; exit 1; }
  grep -qF -- "$want" <<<"$got" || { echo "FAIL: $a --version printed '$got', want $want"; exit 1; }
  echo "$a: $(grep -F -m1 -- "$want" <<<"$got")"
done
/opt/agents/node24/bin/node --version | grep -qx "v$(python3 -c 'import json; print(json.load(open("/opt/agents/versions.json"))["node"])')"
rg --version | head -1; git --version
for c in python3 pip3 curl wget make gcc g++ unzip zip jq less nano ps file; do
  command -v "$c" >/dev/null 2>&1 || { echo "FAIL: $c is missing"; exit 1; }
done
python3 -m venv "$t/venv" && "$t/venv/bin/python" -c 'print("python3 -m venv: ok")'
printf 'int main(void){return 0;}\n' > "$t/a.c" && gcc -o "$t/a" "$t/a.c" && "$t/a" && echo "gcc: compiles and runs"
# Nothing under /opt is world-writable (a session must not be able to change the tools for later ones).
bad=$(find /opt -xdev ! -type l -perm -0002 2>/dev/null | head -5)
[ -z "$bad" ] || { echo "FAIL: world-writable under /opt: $bad"; exit 1; }
echo "/opt: nothing world-writable"

# Exercise the native loopback gateway without signing in or calling a model.
python3 - <<'PY'
import os, subprocess, tempfile, time, urllib.request

with tempfile.TemporaryDirectory() as home:
    env = dict(os.environ, HOME=home, CODEBUDDY_CONFIG_DIR=home + "/config", DISABLE_AUTOUPDATER="1")
    with subprocess.Popen(["/opt/agents/bin/codebuddy", "--serve", "--agent", "cli",
                           "--host", "127.0.0.1", "--port", "4098", "--base-path", "/smoke/p/4098",
                           "--auth", "password"], cwd=home, env=env,
                          stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT) as server:
        try:
            client = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            for _ in range(60):
                if server.poll() is not None:
                    raise SystemExit("WorkBuddy Code exited before serving its web UI")
                try:
                    with client.open("http://127.0.0.1:4098/smoke/p/4098/", timeout=2) as page:
                        if page.headers.get_content_type() == "text/html" and b"<html" in page.read(512).lower():
                            break
                except OSError:
                    pass
                time.sleep(1)
            else:
                raise SystemExit("WorkBuddy Code web UI did not start")
        finally:
            server.terminate()
            try:
                server.wait(timeout=10)
            except subprocess.TimeoutExpired:
                server.kill()
PY
echo "WorkBuddy Code: native web UI started"

# ---- 3. The supervisor ----
/opt/agents/venv/bin/python -c 'import radeon_agents.supervisor.main, radeon_agents.supervisor.ssh, json; print("supervisor imports:", json.load(open("/opt/agents/app/release.json")))'
rc=0; (cd "$t" && env -u AGENTS_AGENT timeout 60 /opt/agents/venv/bin/python -m radeon_agents.supervisor.main >"$t/sup.log" 2>&1) || rc=$?
[ "$rc" != 0 ] && [ "$rc" != 124 ] && grep -q "unknown agent" "$t/sup.log" || { tail -20 "$t/sup.log"; echo "FAIL: the supervisor without settings gave $rc"; exit 1; }
echo "supervisor without settings: stops at once (exit $rc, unknown agent)"
# Its SSH server, started by its own code on AGENTS_SSH_PORT (2222) with its own config (PermitRootLogin
# prohibit-password), accepts the user's key for root.
test "${AGENTS_SSH_PORT:-}" = 2222
ssh-keygen -q -t ed25519 -N '' -f "$t/id" >/dev/null
/opt/agents/venv/bin/python - "$t" <<'PY'
import os, sys
from radeon_agents.supervisor.ssh import SSH
t = sys.argv[1]
s = SSH(os.path.join(t, "ssh"), open(os.path.join(t, "id.pub")).read(), dict(os.environ), port=int(os.environ["AGENTS_SSH_PORT"]), home=t)
s.start()
assert s.state == "on", s.state
PY
o="-p 2222 -i $t/id -o BatchMode=yes -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR"
for i in $(seq 1 20); do ssh $o root@127.0.0.1 true 2>/dev/null && break; sleep 0.5; done
got=$(ssh $o root@127.0.0.1 'echo "$(id -u) $(command -v rg) $(command -v claude)"') || true
kill "$(cat "$t/ssh/sshd.pid")" 2>/dev/null || true
[ "$got" = "0 /opt/agents/bin/rg /opt/agents/bin/claude" ] || { echo "FAIL: ssh as root on 2222 gave '$got'"; exit 1; }
echo "ssh: the supervisor's sshd on 2222 took the key for root, session '$got'"

rm -rf "$t"
echo "SMOKE PASS"
