#!/bin/bash
# Smoke for the agents-qwen4-35b-a3b image on one W7900D. Everything runs as root, the image's default user and the user
# Agents pods run as (owner decision 12-02). Any failed step fails the smoke.
# Strata first and strictest: its libraries are the ones recorded before the Agents layer was installed, the engine
# binary runs (--version), the DFlash2 vocabulary is the pinned one, the serving template renders to the Agents paths
# with every y-stack switch, the real start script runs up to the model check, the server answers with its mock engine,
# and the engine's own HIP runtime initialises the GPU. CI has no copy of the 59 GB Q8_0 GGUF, so the engine itself
# never loads weights or serves here: that needs a W7900D node with the model (see README).
# Then the harnesses at their pinned versions, the supervisor (imports, refuses to start without settings, its SSH
# server on port 2222 takes a key for root), and nothing under /opt is world-writable.
set -euo pipefail
. "$(dirname "$0")/smoke_lib.sh"
openssh_baked
no_in_image_welcome

libs_now() {
  ldd /opt/b0/current/bin/strata | awk '$2 == "=>" && $3 ~ /^\// {print $1, $3}' | while read -r name path; do
    echo "$name $(readlink -f "$path") $(sha256sum "$(readlink -f "$path")" | cut -d' ' -f1)"; done
}
test "$(id -u)" = 0 || { echo "FAIL: the smoke must run as the image's default user, root"; exit 1; }
for c in mkfs.ext4 losetup findmnt truncate mount umount; do
  command -v "$c" >/dev/null || { echo "FAIL: $c is not in the image (the temporary disk needs it)"; exit 1; }
done
grep -m1 -E 'gfx1100' <<<"$(rocminfo)"

# ---- 1. Strata ----
test "$(readlink -f /opt/b0/current)" = /opt/b0/qwen4-y1
test "$(readlink -f /opt/b0/current/bin/strata)" = /opt/strata/build/strata
cat /opt/strata/VERSION
if ldd /opt/b0/current/bin/strata | grep "not found"; then echo "FAIL: strata has unresolved libraries"; exit 1; fi
diff /opt/b0/libs.before <(libs_now) || { echo "FAIL: strata now loads other libraries than before the Agents layer was installed"; exit 1; }
echo "strata libraries: unchanged since before the Agents layer ($(wc -l < /opt/b0/libs.before) libraries, paths and sha256)"
grep -E '^libamdhip64' /opt/b0/libs.before
v=$(timeout 60 /opt/b0/current/bin/strata --version 2>&1) || { echo "FAIL: strata --version"; exit 1; }
[[ "$v" == strata\ * ]] || { echo "FAIL: strata --version printed '$v'"; exit 1; }
echo "strata: $(head -1 <<<"$v")"
echo "e974b4e50c7be83d27b0d75dacd54f5f6f7f48a8a784decc799619acf838c48f  /opt/strata/data/df2-own135k-vocab.bin" | sha256sum -c - \
  || { echo "FAIL: DFlash2 vocabulary changed"; exit 1; }
prof=/opt/strata/models/qwen4-35b-a3b/expert-profile-40x256.bin
python3 -c 'import struct,sys; b=open(sys.argv[1],"rb").read(24); assert b[:4]==b"STRP" and struct.unpack_from("<5I",b,4)[1:3]==(40,256), b' "$prof" || { echo "FAIL: expert profile"; exit 1; }
echo "expert profile: $(stat -c %s "$prof") bytes, 40 x 256"
# The files strata serves Qwen4-35B-A3B from, as the supervisor will look for them: the ones the catalog names, and the
# GGUF they were made from.
/opt/agents/venv/bin/python -c 'import sys
from radeon_agents.common import catalog
from radeon_agents.supervisor import weights
spec = catalog.load().gpu_model("Qwen4-35B-A3B")
folder = spec["prepared"]
assert weights.complete(folder, spec), "files missing in " + folder
rows = weights.listed(folder)
assert rows == [("Qwen4-35B-A3B-Q8_0.gguf", 59402710432)], rows
print("strata model files:", folder, "for", rows[0][0])' || { echo "FAIL: strata model files"; exit 1; }
# The entry point Agents model pods run (python -m radeon_agents.supervisor.strata_serve), and the template it writes
# its slots and context into: rendered as run.sh renders it, every path is this image's and every y-stack switch is set.
/opt/agents/venv/bin/python - <<'PY' || { echo "FAIL: strata_serve and the serving template"; exit 1; }
import json, os, subprocess, tempfile
from radeon_agents.supervisor import strata_serve
assert all(callable(getattr(strata_serve, f)) for f in ("run", "serve", "launch", "private_bundle", "configure"))
t = tempfile.mkdtemp()
command = strata_serve.private_bundle(["/opt/b0/current/run.sh"], os.path.join(t, "b"), 2, 524288, served_name="Qwen4-35B-A3B")
assert os.path.islink(os.path.join(t, "b", "bin", "strata-numa")), "bin/ is copied as links"
subprocess.run(["python3", os.path.join(t, "b", "render.py"), os.path.join(t, "b", "b0-qwen4.json.in"), os.path.join(t, "c.json"),
                "--model", "/m", "--app", "/opt/strata/control", "--b0", os.path.join(t, "b"), "--log", "/l", "--cards", "1",
                "--host", "127.0.0.1", "--port", "8081"], check=True)
c = json.load(open(os.path.join(t, "c.json"))); a = c["args"]
v = lambda k: a[a.index(k) + 1]
assert v("--max-context") == "524288" and c["parallel"] == 2 and c["max_active_requests"] == 2 and c["model_name"] == "Qwen4-35B-A3B"
assert v("--native") == "/m/gguf/Qwen4-35B-A3B-Q8_0.gguf" and v("--pack") == "/m/pack" and v("--mtp") == "/m/mtp-rt"
assert v("--expert-profile") == "/m/expert-profile-40x256.bin" and c["dflash2"]["pack"] == "/m/df2-q8_0.pack"
assert c["tokenizer"] == "/m/pack/tokenizer" and c["gpu"] == [0] and c["drafting"] == "dflash2"
assert os.path.exists(c["exe"]) and c["exe"].endswith("/bin/strata-numa")
for k, want in (("STRATA_RE6_HC", "1"), ("STRATA_RE6_ROUTER_FAST", "2"), ("STRATA_RE4_ROUTER", "2"), ("STRATA_DF2_Q4", "1"),
                ("STRATA_DF2_DRAFT_VOCAB", "/opt/strata/data/df2-own135k-vocab.bin"), ("STRATA_RE6_RSG", "1")):
    assert c["env"][k] == want, (k, c["env"].get(k))
assert os.access(c["env"]["STRATA_DF2_DRAFT_VOCAB"], os.R_OK)
print("strata_serve: bundle copied with links,", len(c["env"]), "settings, 2 x 524288")
PY
(cd /opt/strata/control && /opt/strata/venv/bin/python -c 'import sys; sys.path.insert(0, "."); import serve.server, serve.replicas; assert hasattr(serve.replicas.ReplicaEngine, "heal"); print("strata server imports")')
/opt/strata/venv/bin/python -I -c 'import jsonschema, referencing; print("jsonschema for strict json_schema answers")'
# The real start script, as the supervisor runs it, stops at the model check without a model (exit 2).
t=$(mktemp -d)
rc=0; env B0_MODEL="$t/no-model" B0_LOG="$t/log" B0_CARDS=1 /opt/b0/current/run.sh >"$t/run.log" 2>&1 || rc=$?
grep -q "missing $t/no-model/" "$t/run.log" && [ "$rc" = 2 ] || { cat "$t/run.log"; echo "FAIL: run.sh gave $rc"; exit 1; }
echo "strata run.sh: stops at the model check (exit 2), as expected without a model"
# The server, through b0_serve.py as run.sh starts it, answers with its mock engine.
(cd /opt/strata/control && HOME="$t" /opt/strata/venv/bin/python -s /opt/b0/current/b0_serve.py --engine mock --host 127.0.0.1 --port 18081 >"$t/server.log" 2>&1) &
P=$!
for i in $(seq 1 60); do curl -sf http://127.0.0.1:18081/health >/dev/null && break; kill -0 $P 2>/dev/null || break; sleep 1; done
curl -sf http://127.0.0.1:18081/health >/dev/null || { tail -40 "$t/server.log"; echo "FAIL: the server did not become ready"; exit 1; }
out=$(curl -sf http://127.0.0.1:18081/v1/chat/completions -H 'Content-Type: application/json' \
  -d '{"model":"x","messages":[{"role":"user","content":"hi"}],"max_tokens":32}')
python3 -c 'import json,sys; c=json.loads(sys.argv[1])["choices"][0]["message"]["content"]; assert c.strip(); print("strata server (mock engine):", c.strip()[:40])' "$out"
kill $P
# The engine's own HIP runtime and hipBLASLt (the files strata resolves) bring up the W7900D.
python3 - <<'PY'
import ctypes
libs = dict(l.split()[:2] for l in open("/opt/b0/libs.before"))
hip = ctypes.CDLL(libs["libamdhip64.so.7"])
n = ctypes.c_int()
assert hip.hipGetDeviceCount(ctypes.byref(n)) == 0 and n.value >= 1, "hipGetDeviceCount"
name = ctypes.create_string_buffer(256)
assert hip.hipDeviceGetName(name, 256, 0) == 0, "hipDeviceGetName"
assert hip.hipSetDevice(0) == 0, "hipSetDevice"
free, total = ctypes.c_size_t(), ctypes.c_size_t()
assert hip.hipMemGetInfo(ctypes.byref(free), ctypes.byref(total)) == 0, "hipMemGetInfo"
p = ctypes.c_void_p()
assert hip.hipMalloc(ctypes.byref(p), ctypes.c_size_t(1 << 30)) == 0 and p.value, "hipMalloc 1 GiB"
assert hip.hipMemset(p, 0, ctypes.c_size_t(1 << 30)) == 0 and hip.hipDeviceSynchronize() == 0, "hipMemset"
assert hip.hipFree(p) == 0, "hipFree"
blaslt = "not linked"
if "libhipblaslt.so.1" in libs:
    lt = ctypes.CDLL(libs["libhipblaslt.so.1"])
    h = ctypes.c_void_p()
    assert lt.hipblasLtCreate(ctypes.byref(h)) == 0 and lt.hipblasLtDestroy(h) == 0, "hipblasLtCreate"
    blaslt = "handle ok"
print(f"strata's HIP runtime: {n.value} device(s), {name.value.decode()}, {total.value / 2**30:.1f} GiB, "
      f"1 GiB alloc+memset ok; hipBLASLt {blaslt}")
PY

# No vLLM: this image serves one model with Strata.
[ ! -e /opt/vllm ] && ! command -v vllm >/dev/null 2>&1 || { echo "FAIL: vLLM is in the image"; exit 1; }

# ---- 2. Harnesses and tools ----
for a in claude codex opencode dsh; do
  want=$(python3 -c 'import json,sys; print(json.load(open("/opt/agents/versions.json"))[sys.argv[1]])' "$a")
  got=$(timeout 120 "/opt/agents/bin/$a" --version 2>&1) || { echo "$got"; echo "FAIL: $a --version"; exit 1; }
  grep -qF -- "$want" <<<"$got" || { echo "FAIL: $a --version printed '$got', want $want"; exit 1; }
  echo "$a: $(grep -F -m1 -- "$want" <<<"$got")"
done
/opt/agents/node24/bin/node --version | grep -qx "v$(python3 -c 'import json; print(json.load(open("/opt/agents/versions.json"))["node"])')"
rg --version | head -1; git --version
# Nothing under /opt is world-writable (a session must not be able to change the tools or the engines for later ones).
bad=$(find /opt -xdev ! -type l -perm -0002 2>/dev/null | head -5)
[ -z "$bad" ] || { echo "FAIL: world-writable under /opt: $bad"; exit 1; }
echo "/opt: nothing world-writable"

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
