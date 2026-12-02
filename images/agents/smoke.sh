#!/bin/bash
# Smoke for the agents image on one W7900D. The smoke runs as root; what Agents pods do is run here as UID 1000
# (setpriv, no supplementary groups unless stated), the user the pods run as.
# Strata first and strictest: its libraries are the ones recorded before vLLM was installed, the engine binary runs as
# UID 1000 (--version, --help), its server imports, the real start script runs as UID 1000 up to the model check, and
# the engine's own HIP and hipBLASLt libraries initialise the GPU. CI has no copy of Strata's 76 GB model, so the
# engine itself never loads weights or serves here: that needs a W7900/W7900D node with the model (see README).
# Then vLLM: imports, sees the GPU, a GEMM is correct, and `vllm serve` (the supervisor's command) answers one
# completion on Qwen2.5-0.5B-Instruct with the RDNA3 attention default. Then the harnesses at their pinned versions,
# the supervisor (imports, refuses to start without settings, its SSH server as UID 1000 on port 2222).
set -euo pipefail
. "$(dirname "$0")/smoke_lib.sh"
openssh_baked
no_in_image_welcome

as1000() { setpriv --reuid=1000 --regid=1000 --clear-groups env HOME=/home/agent USER=agent LOGNAME=agent "$@"; }
libs_now() {
  ldd /opt/b0/current/bin/strata | awk '$2 == "=>" && $3 ~ /^\// {print $1, $3}' | while read -r name path; do
    echo "$name $(readlink -f "$path") $(sha256sum "$(readlink -f "$path")" | cut -d' ' -f1)"; done
}
test "$(id -un 1000):$(id -gn 1000)" = "agent:agent" || { echo "FAIL: UID/GID 1000 is not agent:agent"; exit 1; }
grep -m1 -E 'gfx1100' <<<"$(rocminfo)"

# ---- 1. Strata ----
test "$(readlink -f /opt/b0/current)" = /opt/b0/v3.6
if ldd /opt/b0/current/bin/strata | grep "not found"; then echo "FAIL: strata has unresolved libraries"; exit 1; fi
diff /opt/b0/libs.before <(libs_now) || { echo "FAIL: strata now loads other libraries than before vLLM was installed"; exit 1; }
echo "strata libraries: unchanged since before vLLM ($(wc -l < /opt/b0/libs.before) libraries, paths and sha256)"
grep -E '^libamdhip64' /opt/b0/libs.before
v=$(as1000 timeout 60 /opt/b0/current/bin/strata --version)
[[ "$v" == strata\ * ]] || { echo "FAIL: strata --version as UID 1000 printed '$v'"; exit 1; }
as1000 timeout 60 /opt/b0/current/bin/strata --help >/tmp/strata-help.txt 2>&1 || { cat /tmp/strata-help.txt; echo "FAIL: strata --help as UID 1000"; exit 1; }
echo "strata as UID 1000: $v, --help ok ($(wc -l < /tmp/strata-help.txt) lines)"
(cd /opt/strata/control && as1000 /opt/strata/venv/bin/python -c 'import sys; sys.path.insert(0, "."); import serve.server; print("strata server imports (UID 1000)")')
# The real start script, as the supervisor runs it, stops at the model check without a model (exit 2).
t=$(mktemp -d); chown 1000:1000 "$t"
rc=0; as1000 env B0_MODEL="$t/no-model" B0_LOG="$t/log" B0_CARDS=1 /opt/b0/current/run.sh >"$t/run.log" 2>&1 || rc=$?
grep -q "missing $t/no-model/" "$t/run.log" && [ "$rc" = 2 ] || { cat "$t/run.log"; echo "FAIL: run.sh as UID 1000 gave $rc"; exit 1; }
echo "strata run.sh as UID 1000: stops at the model check (exit 2), as expected without a model"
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
lt = ctypes.CDLL(libs["libhipblaslt.so.1"])
h = ctypes.c_void_p()
assert lt.hipblasLtCreate(ctypes.byref(h)) == 0 and lt.hipblasLtDestroy(h) == 0, "hipblasLtCreate"
print(f"strata's HIP runtime: {n.value} device(s), {name.value.decode()}, {total.value / 2**30:.1f} GiB, "
      f"1 GiB alloc+memset ok; hipBLASLt handle ok")
PY

# ---- 2. vLLM ----
test "$(command -v vllm)" = /opt/agents/bin/vllm && test "$(readlink -f /opt/agents/bin/vllm)" = /opt/vllm/bin/vllm
test "$(readlink -f /opt/agents/bin/hf)" = /opt/vllm/bin/hf
vv=$(as1000 timeout 300 vllm --version 2>/dev/null | tail -1)
[[ "$vv" == 0.33.0* ]] || { echo "FAIL: vllm --version as UID 1000 printed '$vv'"; exit 1; }
echo "vllm --version (UID 1000): $vv"
/opt/vllm/bin/python - <<'PY'
import torch, vllm
assert torch.cuda.is_available(), "torch sees no GPU"
arch = torch.cuda.get_device_properties(0).gcnArchName
a = torch.randn(1024, 1024, device="cuda", dtype=torch.float16); b = torch.randn(1024, 1024, device="cuda", dtype=torch.float16)
err = ((a @ b).float().cpu() - a.float().cpu() @ b.float().cpu()).abs().max().item()
assert err < 0.5, f"GEMM error {err}"
print(f"vllm {vllm.__version__}, torch {torch.__version__} (HIP {torch.version.hip}) on {arch}; fp16 GEMM max error {err:.3f}")
import vllm.platforms.rocm as r
assert getattr(r.RocmPlatform, "_rc_rdna3_defaults", False), "rc_vllm_defaults did not load"
print("rc_vllm_defaults: loaded")
PY
MODEL=${SMOKE_MODEL_DIR:-/models/Qwen2.5-0.5B-Instruct}
if [ ! -f "$MODEL/config.json" ]; then
  MODEL=$(mktemp -d)/Qwen2.5-0.5B-Instruct
  echo "downloading Qwen/Qwen2.5-0.5B-Instruct via ${HF_ENDPOINT:-huggingface.co}"
  /opt/vllm/bin/python -c 'import sys; from huggingface_hub import snapshot_download as s; s("Qwen/Qwen2.5-0.5B-Instruct", local_dir=sys.argv[1])' "$MODEL"
fi
(vllm serve "$MODEL" --served-model-name smoke --port 18000 --max-model-len 2048 --gpu-memory-utilization 0.5 >/tmp/vllm.log 2>&1 &)
for i in $(seq 1 120); do curl -sf http://127.0.0.1:18000/health >/dev/null && break; sleep 5; done
curl -sf http://127.0.0.1:18000/health >/dev/null || { tail -60 /tmp/vllm.log; echo "FAIL: vllm serve did not start"; exit 1; }
grep -q "segmented Triton attention" /tmp/vllm.log || { grep -i -m5 "backend" /tmp/vllm.log; echo "FAIL: default backend is not ROCM_SEGMENTED_ATTN"; exit 1; }
out=$(curl -sf http://127.0.0.1:18000/v1/completions -H 'Content-Type: application/json' \
  -d '{"model": "smoke", "prompt": "The capital of France is", "max_tokens": 8, "temperature": 0}')
python3 -c 'import json,sys; t=json.loads(sys.argv[1])["choices"][0]["text"]; assert t.strip(), "empty completion"; print("vllm completion:", repr(t))' "$out"
pkill -f "vllm serve" || true; for i in $(seq 1 30); do pgrep -f "vllm serve" >/dev/null || break; sleep 2; done
diff /opt/b0/libs.before <(libs_now) >/dev/null || { echo "FAIL: strata's libraries changed"; exit 1; }

# ---- 3. Harnesses and tools, as UID 1000 ----
for a in claude codex opencode dsh; do
  want=$(python3 -c 'import json,sys; print(json.load(open("/opt/agents/versions.json"))[sys.argv[1]])' "$a")
  got=$(as1000 timeout 120 "/opt/agents/bin/$a" --version 2>&1) || { echo "$got"; echo "FAIL: $a --version as UID 1000"; exit 1; }
  grep -qF -- "$want" <<<"$got" || { echo "FAIL: $a --version printed '$got', want $want"; exit 1; }
  echo "$a: $(grep -F -m1 -- "$want" <<<"$got")"
done
as1000 /opt/agents/node24/bin/node --version | grep -qx "v$(python3 -c 'import json; print(json.load(open("/opt/agents/versions.json"))["node"])')"
as1000 rg --version | head -1; as1000 git --version
bad=$(as1000 find /opt/agents /opt/strata /opt/b0 /opt/vllm ! -readable 2>/dev/null | head -5)
[ -z "$bad" ] || { echo "FAIL: not readable by UID 1000: $bad"; exit 1; }

# ---- 4. The supervisor, as UID 1000 ----
as1000 /opt/agents/venv/bin/python -c 'import radeon_agents.supervisor.main, radeon_agents.supervisor.ssh, json; print("supervisor imports:", json.load(open("/opt/agents/app/release.json")))'
rc=0; (cd "$t" && as1000 env -u AGENTS_AGENT timeout 60 /opt/agents/venv/bin/python -m radeon_agents.supervisor.main >"$t/sup.log" 2>&1) || rc=$?
[ "$rc" != 0 ] && [ "$rc" != 124 ] && grep -q "unknown agent" "$t/sup.log" || { tail -20 "$t/sup.log"; echo "FAIL: the supervisor without settings gave $rc"; exit 1; }
echo "supervisor without settings: stops at once (exit $rc, unknown agent)"
# Its SSH server, started by its own code as UID 1000 on AGENTS_SSH_PORT (2222), accepts the user's key.
test "${AGENTS_SSH_PORT:-}" = 2222
ssh-keygen -q -t ed25519 -N '' -f "$t/id" >/dev/null; chown 1000:1000 "$t/id"*
as1000 /opt/agents/venv/bin/python - "$t" <<'PY'
import os, sys
from radeon_agents.supervisor.ssh import SSH
t = sys.argv[1]
s = SSH(os.path.join(t, "ssh"), open(os.path.join(t, "id.pub")).read(), dict(os.environ), port=int(os.environ["AGENTS_SSH_PORT"]), home=t)
s.start()
assert s.state == "on", s.state
PY
o="-p 2222 -i $t/id -o BatchMode=yes -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR"
for i in $(seq 1 20); do ssh $o agent@127.0.0.1 true 2>/dev/null && break; sleep 0.5; done
got=$(ssh $o agent@127.0.0.1 'echo "$(id -u) $(command -v vllm) $(command -v claude)"')
kill "$(cat "$t/ssh/sshd.pid")" 2>/dev/null || true
[ "$got" = "1000 /opt/agents/bin/vllm /opt/agents/bin/claude" ] || { echo "FAIL: ssh as agent on 2222 gave '$got'"; exit 1; }
echo "ssh: the supervisor's sshd as UID 1000 on 2222, session '$got'"

# ---- Information only: the GPU as UID 1000 depends on the node's device permissions and the pod's groups ----
ls -l /dev/kfd /dev/dri/renderD* 2>/dev/null || true
for g in clear init; do
  ok=$(setpriv --reuid=1000 --regid=1000 --${g}-groups env HOME=/home/agent /opt/vllm/bin/python -c 'import torch; print(torch.cuda.is_available())' 2>/dev/null || echo error)
  echo "info: torch sees the GPU as UID 1000 with ${g} groups ($(setpriv --reuid=1000 --regid=1000 --${g}-groups id -G)): $ok"
done
rm -rf "$t"
echo "SMOKE PASS"
