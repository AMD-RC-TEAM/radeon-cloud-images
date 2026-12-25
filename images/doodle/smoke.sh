#!/bin/bash
# Smoke for doodle on one W7900D, run the way Creative Factory runs it: as the image's non-root user, /app/start.sh.
#  1. GPU visible to torch; the image does not run as root.
#  2. start.sh downloads the pinned models (about 26 GB) into MODELS_DIR, warms up both, and /health answers 200.
#  3. The home page includes the gallery controls. /api/options lists SDXL-Lightning and FLUX.2 klein.
#     /api/generate on a drawn circle returns a non-blank 768x768 JPEG from each. A body over the limit gets 413
#     before it is read, a JPEG or a sketch over 1024 px gets 400, and 10 klein requests at once overflow its queue
#     (503). /api/gpu is gone (404).
#  4. A second start finds the marker and skips the download.
set -euo pipefail
. "$(dirname "$0")/smoke_lib.sh"
grep -m1 -E 'gfx1[12][0-9]{2}' <<<"$(rocminfo)"
python3 -c 'import torch; print("torch", torch.__version__); assert torch.cuda.is_available()'
[ "$(id -u)" != 0 ] || { echo "FAIL: the image runs as root"; exit 1; }

# The CI node's HF cache (/hf-cache) keeps the 26 GB between smokes when this user may write there; otherwise /tmp.
if [ -n "${DOODLE_SMOKE_MODELS:-}" ]; then export MODELS_DIR=$DOODLE_SMOKE_MODELS
elif mkdir -p /hf-cache/doodle/models 2>/dev/null && [ -w /hf-cache/doodle/models ]; then export MODELS_DIR=/hf-cache/doodle/models
else export MODELS_DIR=/tmp/models; fi
mkdir -p "$HF_HOME" 2>/dev/null && [ -w "$HF_HOME" ] || export HF_HOME=/tmp/hf

serve() {   # start like the container CMD, wait for /health; $1 log file, $2 tries of 5 s
  /app/start.sh >"$1" 2>&1 & pid=$!
  for i in $(seq 1 "$2"); do
    curl -sf http://127.0.0.1:7860/health >/dev/null && return 0
    kill -0 $pid 2>/dev/null || { tail -40 "$1"; echo "FAIL: start.sh exited"; return 1; }
    sleep 5
  done
  tail -40 "$1"; echo "FAIL: /health not 200 after $(( $2 * 5 )) s"; return 1
}

t0=$SECONDS; serve /tmp/doodle1.log 540
echo "first start: /health 200 after $((SECONDS - t0)) s (MODELS_DIR=$MODELS_DIR)"
python3 - <<'PY'
import base64, http.client, io, json, urllib.error, urllib.request
from concurrent.futures import ThreadPoolExecutor
from PIL import Image, ImageDraw, ImageStat
URL = "http://127.0.0.1:7860"
# Catch stale or missing frontend files. Browser interactions are tested separately.
with urllib.request.urlopen(URL + "/", timeout=10) as page:
    html = page.read().decode("utf-8")
for control in ("gallery", "restoreWork", "deleteWork", "detailDownload", "downloadCard"):
    assert f'id="{control}"' in html, f"FAIL: home page missing {control}"
print("gallery controls: OK")

models = [m["key"] for m in json.load(urllib.request.urlopen(URL + "/api/options", timeout=10))["models"]]
print("models:", models)
assert models == ["sdxl-lightning", "flux2-klein"], f"FAIL: models {models}"

def circle(side, fmt="PNG"):   # a data URL of a drawn circle
    sk = Image.new("RGB", (side, side), "white")
    ImageDraw.Draw(sk).ellipse((side // 4, side // 4, side * 3 // 4, side * 3 // 4), outline="black", width=10)
    buf = io.BytesIO(); sk.save(buf, fmt)
    return f"data:image/{fmt.lower()};base64," + base64.b64encode(buf.getvalue()).decode()

def generate(sketch, model="sdxl-lightning", style="watercolor", seed=42):   # (status, JSON body)
    body = json.dumps({"sketch": sketch, "style": style, "seed": seed, "subject": "cat", "model": model}).encode()
    req = urllib.request.Request(URL + "/api/generate", data=body, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        return e.code, json.load(e)

sketch = circle(768)
for model, style in (("sdxl-lightning", "watercolor"), ("flux2-klein", "christmas")):
    status, r = generate(sketch, model, style)
    assert status == 200, f"FAIL: {model} returned {status} {r}"
    prefix, data = r["image"].split(",", 1)
    im = Image.open(io.BytesIO(base64.b64decode(data)))
    assert prefix == "data:image/jpeg;base64" and im.format == "JPEG", f"FAIL: {model} did not return a JPEG"
    sd = ImageStat.Stat(im.convert("L")).stddev[0]
    print(f"generate {model} {style}: {im.size[0]}x{im.size[1]} {im.format} in {r['seconds']} s, luminance stddev {sd:.1f}")
    assert r["model"] == model and im.size == (768, 768) and sd > 10, f"FAIL: {model} gave a blank image"
# Only the headers are sent: the server must refuse on Content-Length alone.
conn = http.client.HTTPConnection("127.0.0.1", 7860, timeout=10)
conn.putrequest("POST", "/api/generate")
conn.putheader("Content-Type", "application/json")
conn.putheader("Content-Length", "3000000")
conn.endheaders()
status = conn.getresponse().status
print("3 MB request:", status)
assert status == 413, f"FAIL: a 3 MB request got {status}"
for name, bad, detail in (("JPEG sketch", circle(64, "JPEG"), "sketch must be a PNG data URL"),
                          ("1025 px sketch", circle(1025), "sketch too large")):
    status, r = generate(bad)
    print(f"{name}: {status} {r['detail']}")
    assert (status, r["detail"]) == (400, detail), f"FAIL: {name} got {status} {r}"
# klein's line holds 6 (running and waiting); 10 at once leave some 503 "busy" right away.
with ThreadPoolExecutor(10) as ex:
    codes = sorted(s for s, _ in ex.map(lambda seed: generate(sketch, "flux2-klein", seed=seed), range(10)))
print("10 klein at once:", {c: codes.count(c) for c in sorted(set(codes))})
assert set(codes) == {200, 503} and codes.count(200) >= 6, f"FAIL: queue cap {codes}"
try:
    urllib.request.urlopen(URL + "/api/gpu", timeout=10)
    raise SystemExit("FAIL: /api/gpu still answers")
except urllib.error.HTTPError as e:
    assert e.code == 404, f"FAIL: /api/gpu returned {e.code}"
print("/api/gpu: 404")
PY
kill $pid; wait $pid 2>/dev/null || true

t0=$SECONDS; serve /tmp/doodle2.log 120
grep -q "skipping download" /tmp/doodle2.log || { echo "FAIL: the second start downloaded again"; exit 1; }
echo "second start: download skipped, /health 200 after $((SECONDS - t0)) s"
kill $pid; wait $pid 2>/dev/null || true
torch_gemm_floor   # fp32/bf16 matmul speed with TORCH_BLAS_PREFER_HIPBLASLT=0
echo "SMOKE PASS"
