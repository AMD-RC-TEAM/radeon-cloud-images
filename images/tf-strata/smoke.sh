#!/bin/bash
# tf-strata: CI has no Qwen4 model, so the real-model gate (all layers on the GPU, MTP draft loaded, selfcheck hash, re5_func,
# GSM8K) is radeon-engine5's on the candidate digest. Here: the engine binary loads its ROCm libraries and runs; tf-serve
# refuses a missing model and staged files that differ from the pinned SHA256SUMS; the config is templated to the mount
# paths with the production alias; and the server (mock engine) answers /health, /v1/models and a chat as uid 65534.
set -euo pipefail
grep -m1 -E 'gfx1100' <<<"$(rocminfo)"
cat /opt/strata/VERSION
! ldd /opt/strata/build/strata | grep "not found"
v=$(/opt/strata/build/strata --version 2>&1) || { echo "$v" | head -5 || true; echo "FAIL: strata --version exited non-zero"; exit 1; }
echo "$v" | head -2; grep -q '^strata ' <<<"$v" || { echo "FAIL: unexpected strata --version output"; exit 1; }
# strict json_schema is only enforced when jsonschema imports under the server's interpreter
python3 -I -c 'import jsonschema, referencing; from jsonschema import Draft202012Validator as V; V({"type":"object","properties":{"age":{"type":"integer"}}}).validate({"age":72}); assert not V({"properties":{"age":{"type":"integer"}}}).is_valid({"age":"72"}); print("jsonschema", jsonschema.__version__ if hasattr(jsonschema,"__version__") else "ok")'
# the DFlash2 draft vocabulary is in the image and readable by the serving uid (an unreadable file only warns and the
# engine silently uses the full head)
setpriv --reuid=65534 --regid=65534 --clear-groups test -r /opt/strata/data/df2-own135k-vocab.bin || { echo "FAIL: DFlash2 vocabulary not readable as 65534"; exit 1; }
echo "e974b4e50c7be83d27b0d75dacd54f5f6f7f48a8a784decc799619acf838c48f  /opt/strata/data/df2-own135k-vocab.bin" | sha256sum -c - || { echo "FAIL: DFlash2 vocabulary changed"; exit 1; }
nobody() { setpriv --reuid=65534 --regid=65534 --clear-groups "$@"; }

# tf-serve refusals (the checks that run before the engine starts)
S=/tmp/stage; rm -rf $S; mkdir -p $S/pack/tokenizer $S/mtp-rt; echo a > $S/pack/x; echo b > $S/expert-profile-40x256.bin
(cd $S && sha256sum pack/x expert-profile-40x256.bin > SHA256SUMS); M=/tmp/model.gguf; echo m > $M; chmod -R a+rX $S $M
pin=$(sha256sum $S/SHA256SUMS | cut -d' ' -f1)
expect_fail() { local want=$1; shift; out=$(nobody env "$@" STRATA_RUN_DIR=/tmp/run1 tf-serve 2>&1) && { echo "FAIL: tf-serve started ($want)"; exit 1; }
  grep -q "$want" <<<"$out" || { echo "$out"; echo "FAIL: expected '$want'"; exit 1; }; echo "refused: $want"; }
expect_fail "not the pinned GGUF" MODEL=$M STRATA_STAGE=$S STRATA_STAGE_SUMS_SHA256=$pin
expect_fail "model file not found" MODEL=/nonexistent STRATA_STAGE=$S STRATA_STAGE_SUMS_SHA256=$pin
expect_fail "not the pinned one" STRATA_MODEL_SIZE= STRATA_MODEL_HEAD_SHA256= MODEL=$M STRATA_STAGE=$S STRATA_STAGE_SUMS_SHA256=0000
expect_fail "dflash2 pack not found" STRATA_MODEL_SIZE= STRATA_MODEL_HEAD_SHA256= MODEL=$M STRATA_STAGE=$S STRATA_STAGE_SUMS_SHA256=$pin STRATA_DF2_PACK=/nonexistent
echo d > /tmp/df2.pack; chmod 644 /tmp/df2.pack
expect_fail "dflash2 pack is not the pinned one" STRATA_MODEL_SIZE= STRATA_MODEL_HEAD_SHA256= MODEL=$M STRATA_STAGE=$S STRATA_STAGE_SUMS_SHA256=$pin STRATA_DF2_PACK=/tmp/df2.pack
echo changed > $S/pack/x
expect_fail "differ from SHA256SUMS" STRATA_MODEL_SIZE= STRATA_MODEL_HEAD_SHA256= MODEL=$M STRATA_STAGE=$S STRATA_STAGE_SUMS_SHA256=$pin

# config templating, written as uid 65534 into the run dir
mkdir -p /tmp/run2 && chown 65534:65534 /tmp/run2
nobody python3 -I /opt/strata/stage_config.py /opt/strata/config.template.json /tmp/run2/config.json /models/x/stage /models/x/m.gguf
python3 -I - <<'PY'
import json; c = json.load(open("/tmp/run2/config.json")); a = c["args"]
v = lambda k: a[a.index(k) + 1]
assert c["model_name"] == "Qwen4-35B-A3B-Fast" and c["exe"] == "/opt/strata/build/strata" and c["replica_cpus"] is False and c["env"]["STRATA_PF_SWITCH_MIN_T"] == "1024" and c["webui"] is False, c
assert v("--native") == "/models/x/m.gguf" and v("--pack") == "/models/x/stage/pack" and v("--mtp") == "/models/x/stage/mtp-rt"
assert v("--conversation-cache-mib") == "24576" and c["answer_room"] is False and c["sampling"] == {"temperature": 1.0, "top_p": 0.95, "top_k": 20, "min_p": 0.05, "presence_penalty": 0} and c["log"] == "/tmp/run2/engine.log"
assert v("--max-context") == "262144" and v("--spec") == "2" and c["tokenizer"] == "/models/x/stage/pack/tokenizer" and c["drafting"] == "dflash2" and c["dflash2"]["pack"] == "/models/qwen4-35b-a3b/df2-q8_0.pack"
print("config OK:", len(c["env"]), "env keys,", len(a), "args")
PY
nobody env STRATA_CONV_CACHE_MIB=8192 python3 -I /opt/strata/stage_config.py /opt/strata/config.template.json /tmp/run2/c2.json /s /m.gguf
python3 -I -c 'import json; a=json.load(open("/tmp/run2/c2.json"))["args"]; assert a[a.index("--conversation-cache-mib")+1]=="8192"; print("cache override OK")'
nobody env STRATA_MODEL_NAME=renamed python3 -I /opt/strata/stage_config.py /opt/strata/config.template.json /tmp/run2/c3.json /s /m.gguf
python3 -I -c 'import json; assert json.load(open("/tmp/run2/c3.json"))["model_name"]=="renamed"; print("model name override OK")'
nobody env STRATA_CPUSLICE=1 python3 -I /opt/strata/stage_config.py /opt/strata/config.template.json /tmp/run2/c4.json /s /m.gguf
python3 -I -c 'import json; c=json.load(open("/tmp/run2/c4.json")); assert c["exe"]=="/opt/strata/build/strata-numa" and c["replica_cpus"] is False; print("cpuslice exe OK")'
# the wrapper runs as uid 65534 under the production seccomp profile (image.yaml smoke_seccomp) and must restrict the
# engine to a CPU slice smaller than the pod's set even when memory binding is refused (12-05: GT got no slice at all)
printf '#!/bin/sh\ngrep Cpus_allowed_list /proc/self/status\n' > /tmp/aff.sh && chmod 755 /tmp/aff.sh
all=$(grep Cpus_allowed_list /proc/self/status | awk '{print $2}')
w=$(nobody env STRATA_NUMA_TARGET=/tmp/aff.sh HIP_VISIBLE_DEVICES=0 /opt/strata/build/strata-numa 2>&1) || { echo "$w"; echo "FAIL: strata-numa exited non-zero"; exit 1; }
echo "$w" | head -4; grep -q '^strata-numa: ' <<<"$w" || { echo "FAIL: no strata-numa status line"; exit 1; }
got=$(grep '^Cpus_allowed_list' <<<"$w" | awk '{print $2}' | tail -1)
echo "pod cpus $all -> engine cpus $got"
[ -n "$got" ] && [ "$got" != "$all" ] || { echo "FAIL: the engine was not restricted to a CPU slice"; exit 1; }

# the server and its Python packages, with the mock engine, as uid 65534
cd /opt/strata/control
nobody env HOME=/tmp TMPDIR=/tmp python3 -s serve/server.py --engine mock --host 127.0.0.1 --port 8000 > /tmp/server.log 2>&1 &
P=$!
for i in $(seq 1 60); do curl -sf http://127.0.0.1:8000/health >/dev/null && break; kill -0 $P 2>/dev/null || break; sleep 1; done
curl -sf http://127.0.0.1:8000/health >/dev/null || { tail -40 /tmp/server.log || true; echo "FAIL: server did not become ready"; exit 1; }
curl -sf http://127.0.0.1:8000/v1/models | head -c 300; echo
out=$(curl -sf http://127.0.0.1:8000/v1/chat/completions -H 'Content-Type: application/json' \
  -d '{"model":"x","messages":[{"role":"user","content":"hi"}],"max_tokens":32}')
python3 -c 'import json,sys; d=json.loads(sys.argv[1]); c=d["choices"][0]["message"]["content"]; print("completion:", c.strip()[:60]); assert c.strip()' "$out"
kill $P
echo "SMOKE PASS"
