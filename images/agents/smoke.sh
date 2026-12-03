#!/bin/bash
# Smoke for the agents image on one W7900D. Everything runs as root, the image's default user and the user Agents pods
# run as (owner decision 12-02). Any failed step fails the smoke.
# Strata first and strictest: its libraries are the ones recorded before vLLM was installed, the engine binary runs
# (--version, --help), its server imports, the real start script runs up to the model check, and the engine's own HIP
# and hipBLASLt libraries initialise the GPU. CI has no copy of Strata's 76 GB model, so the
# engine itself never loads weights or serves here: that needs a W7900/W7900D node with the model (see README).
# Then vLLM: imports, sees the GPU, a GEMM is correct, and `vllm serve` (the supervisor's command) answers one
# completion on Qwen2.5-0.5B-Instruct with the RDNA3 attention default. Then the harnesses at their pinned versions,
# the supervisor (imports, refuses to start without settings, its SSH server on port 2222 takes a key for root), and
# nothing under /opt is world-writable.
set -euo pipefail
. "$(dirname "$0")/smoke_lib.sh"
openssh_baked
no_in_image_welcome

libs_now() {
  ldd /opt/b0/current/bin/strata | awk '$2 == "=>" && $3 ~ /^\// {print $1, $3}' | while read -r name path; do
    echo "$name $(readlink -f "$path") $(sha256sum "$(readlink -f "$path")" | cut -d' ' -f1)"; done
}
test "$(id -u)" = 0 || { echo "FAIL: the smoke must run as the image's default user, root"; exit 1; }
grep -m1 -E 'gfx1100' <<<"$(rocminfo)"

# ---- 1. Strata ----
test "$(readlink -f /opt/b0/current)" = /opt/b0/v3.6
if ldd /opt/b0/current/bin/strata | grep "not found"; then echo "FAIL: strata has unresolved libraries"; exit 1; fi
diff /opt/b0/libs.before <(libs_now) || { echo "FAIL: strata now loads other libraries than before vLLM was installed"; exit 1; }
echo "strata libraries: unchanged since before vLLM ($(wc -l < /opt/b0/libs.before) libraries, paths and sha256)"
grep -E '^libamdhip64' /opt/b0/libs.before
v=$(timeout 60 /opt/b0/current/bin/strata --version) || { echo "FAIL: strata --version"; exit 1; }
[[ "$v" == strata\ * ]] || { echo "FAIL: strata --version printed '$v'"; exit 1; }
timeout 60 /opt/b0/current/bin/strata --help >/tmp/strata-help.txt 2>&1 || { cat /tmp/strata-help.txt; echo "FAIL: strata --help"; exit 1; }
echo "strata: $v, --help ok ($(wc -l < /tmp/strata-help.txt) lines)"
prof=/opt/strata/models/qwen38-flash-next/expert-profile.bin
python3 -c 'import struct,sys; b=open(sys.argv[1],"rb").read(24); assert b[:4]==b"STRP" and struct.unpack_from("<5I",b,4)[1:3]==(48,512), b' "$prof" || { echo "FAIL: expert profile"; exit 1; }
echo "expert profile: $(stat -c %s "$prof") bytes, 48 x 512"
# The files strata serves Qwen3.8-Flash-Next from, as the supervisor will look for them: whole, and with the list of
# the GGUF shards they were made from.
/opt/agents/venv/bin/python -c 'import sys
from radeon_agents.common import catalog
from radeon_agents.supervisor import weights
spec = catalog.load().gpu_model("Qwen3.8-Flash-Next")
folder = spec["prepared"]
assert weights.complete(folder), "files missing in " + folder
rows = weights.listed(folder)
assert len(rows) == 2 and sum(size for _, size in rows) > 70e9, rows
print("strata model files:", folder, "for", ", ".join(name for name, _ in rows))' || { echo "FAIL: strata model files"; exit 1; }
/opt/strata/venv/bin/python -c 'import sys; sys.path.insert(0, "/opt/strata/control/tools"); import _paths; _paths.add_gguf_py(); import gguf; assert gguf.GGMLQuantizationType(42).name == "Q2_0"; print("prepare tools: gguf-py", gguf.__file__)' || { echo "FAIL: gguf-py for the prepare tools"; exit 1; }
(cd /opt/strata/control && /opt/strata/venv/bin/python -c 'import sys; sys.path.insert(0, "."); import serve.server; print("strata server imports")')
# The real start script, as the supervisor runs it, stops at the model check without a model (exit 2).
t=$(mktemp -d)
rc=0; env B0_MODEL="$t/no-model" B0_LOG="$t/log" B0_CARDS=1 /opt/b0/current/run.sh >"$t/run.log" 2>&1 || rc=$?
grep -q "missing $t/no-model/" "$t/run.log" && [ "$rc" = 2 ] || { cat "$t/run.log"; echo "FAIL: run.sh gave $rc"; exit 1; }
echo "strata run.sh: stops at the model check (exit 2), as expected without a model"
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
vv=$(timeout 300 vllm --version 2>/tmp/vllm-version.err) || { tail -20 /tmp/vllm-version.err; echo "FAIL: vllm --version"; exit 1; }
vv=$(tail -1 <<<"$vv")
[[ "$vv" == 0.33.0* ]] || { echo "FAIL: vllm --version printed '$vv'"; exit 1; }
echo "vllm --version: $vv"
/opt/vllm/bin/python - <<'PY' || { echo "FAIL: vLLM / torch on the GPU"; exit 1; }
import torch, vllm
assert torch.cuda.is_available(), "torch sees no GPU"
arch = torch.cuda.get_device_properties(0).gcnArchName
a = torch.randn(1024, 1024, device="cuda", dtype=torch.float16); b = torch.randn(1024, 1024, device="cuda", dtype=torch.float16)
err = ((a @ b).float().cpu() - a.float().cpu() @ b.float().cpu()).abs().max().item()
assert err < 0.5, f"GEMM error {err}"
print(f"vllm {vllm.__version__}, torch {torch.__version__} (HIP {torch.version.hip}) on {arch}; fp16 GEMM max error {err:.3f}")
maps = [l.split()[-1] for l in open("/proc/self/maps") if "/" in l]
rocm = sorted({m for m in maps if any(n in m for n in ("libamdhip64", "libhsa-runtime64", "libamd_comgr", "librocblas", "libhipblas"))})
assert rocm and all(m.startswith("/opt/rocm") or "/opt/vllm/" in m for m in rocm), f"ROCm libraries loaded from elsewhere: {rocm}"
print("torch on the GPU loads ROCm from:", ", ".join(sorted({m.rsplit("/", 1)[0] for m in rocm})))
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
  -d '{"model": "smoke", "prompt": "The capital of France is", "max_tokens": 8, "temperature": 0}') \
  || { tail -40 /tmp/vllm.log; echo "FAIL: the completion request failed"; exit 1; }
python3 -c 'import json,sys; t=json.loads(sys.argv[1])["choices"][0]["text"]; assert t.strip(), "empty completion"; print("vllm completion:", repr(t))' "$out" \
  || { echo "FAIL: no completion text: ${out:0:300}"; exit 1; }
pkill -f "vllm serve" || true; for i in $(seq 1 30); do pgrep -f "vllm serve" >/dev/null || break; sleep 2; done
diff /opt/b0/libs.before <(libs_now) >/dev/null || { echo "FAIL: strata's libraries changed"; exit 1; }

# ---- 3. Harnesses and tools ----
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

# ---- 4. The supervisor ----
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
got=$(ssh $o root@127.0.0.1 'echo "$(id -u) $(command -v vllm) $(command -v claude)"') || true
kill "$(cat "$t/ssh/sshd.pid")" 2>/dev/null || true
[ "$got" = "0 /opt/agents/bin/vllm /opt/agents/bin/claude" ] || { echo "FAIL: ssh as root on 2222 gave '$got'"; exit 1; }
echo "ssh: the supervisor's sshd on 2222 took the key for root, session '$got'"

rm -rf "$t"
echo "SMOKE PASS"
