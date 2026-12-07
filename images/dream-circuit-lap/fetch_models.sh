#!/bin/sh
# The Qwen Image 2.1 files (models.txt) for the course's local car edit. Used in place when the platform mounts them
# read-only at /models/dream-circuit-lap/Qwen-Image-2.1 (pre-loaded for events); otherwise downloaded on demand into
# $DREAM_CIRCUIT_MODELS_DIR (the user's workspace). Files already downloaded and verified are kept, so a restart does not
# download again. The course notebook runs this from its car edit cell; --check only reports, exit 1 if any is missing.
# Public Hugging Face files go through our relay https://hf.oneclickamd.ai first (D-20261127-20), hf-mirror.com second.
set -eu
mount=/models/dream-circuit-lap/Qwen-Image-2.1
dir=${DREAM_CIRCUIT_MODELS_DIR:-/workspace/dream-circuit-lap/models/qwen-image-2.1}
rev=${QWEN_IMAGE_REVISION:-aacf31a6d48e707f352ecba714cee0680da3479b}
grep -v '^#' /opt/dream-circuit-lap/models.txt | {
  missing=0
  while read -r sha path; do
    f="$dir/$path"
    if [ -f "$mount/$path" ]; then
      echo "found $mount/$path"
    elif [ -f "$f" ] && [ "$(cat "$f.sha256" 2>/dev/null)" = "$sha" ]; then
      echo "found $f"
    elif [ "${1:-}" = --check ]; then
      echo "missing $f"
      missing=1
    else
      u="Comfy-Org/Qwen-Image-2.1/resolve/$rev/$path"
      mkdir -p "$(dirname "$f")"
      python3 /opt/dream-circuit-lap/fetch.py file "$sha" "$f" "https://hf.oneclickamd.ai/$u" "https://hf-mirror.com/$u"
      echo "$sha" > "$f.sha256"
    fi
  done
  exit $missing
}
