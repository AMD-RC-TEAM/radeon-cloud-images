#!/bin/bash
# Exercise the actual contest model on one gfx1100 GPU.
set -euo pipefail
. "$(dirname "$0")/smoke_lib.sh"
jupyterlab_fast_path
openssh_baked
no_in_image_welcome
PYTHONPATH=/opt/contest python3 -c 'from rcnative.model import EntryClass; assert EntryClass.__name__ == "Qwen4NativeForCausalLM"; print("Qwen4 native model imported")'
PORT=30000
grep -m1 -E 'gfx1100' <<<"$(rocminfo)"
python3 -c 'import sglang, torch; print("sglang", sglang.__version__, "torch", torch.__version__); assert torch.cuda.is_available()'
python3 -c 'import importlib.metadata as m; print("sglang-radeon-rdna3", m.version("sglang-radeon-rdna3"))'
python3 -c 'import sgl_kernel, os; print("sgl_kernel", os.path.dirname(sgl_kernel.__file__))'
python3 - <<'PY'
from sglang.srt import server_args as sa
assert getattr(sa.ServerArgs, "_rc_rdna3_defaults", False), "rc_sglang_defaults did not load"
print("rc_sglang_defaults: loaded")
PY

cd /opt/contest
export RC_DATA=${RC_DATA:-${HF_HOME:-/workspace}/sglang-contest/ud-q4-k-m}
# A pre-populated cache must also work without ModelScope access.
if ! (cd "$RC_DATA" && sha256sum -c /opt/contest/checksums.txt); then
  python3 download.py
fi
LOG=$(mktemp)
setsid bash serve.sh >"$LOG" 2>&1 &
pid=$!
cleanup() {
  if [ "$?" -ne 0 ]; then tail -60 "$LOG"; fi
  kill -TERM -- "-$pid" 2>/dev/null || true
}
trap cleanup EXIT
for _ in $(seq 1 180); do
  kill -0 "$pid"
  if curl -fs -m 3 "http://127.0.0.1:$PORT/health" >/dev/null; then break; fi
  sleep 5
done
python3 - <<'PY'
import requests
for question, expected in [("请只回复数字，17+25等于多少？", "42"),
                           ("What is the capital of France?", "Paris")]:
    r = requests.post("http://127.0.0.1:30000/v1/chat/completions", timeout=120, json={
        "model": "qwen4", "messages": [{"role": "user", "content": question}],
        "temperature": 0, "max_tokens": 80, "chat_template_kwargs": {"enable_thinking": False},
    })
    r.raise_for_status()
    text = r.json()["choices"][0]["message"]["content"]
    assert expected in text, text
    print("Qwen4 chat:", text)
PY
grep 'Qwen4NativeForCausalLM.forward True 40 layers, finite' "$LOG"
echo "SMOKE PASS"
