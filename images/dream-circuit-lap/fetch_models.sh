#!/bin/sh
# Download the Qwen Image 2.1 files (models.txt) for the course's local car edit into $DREAM_CIRCUIT_MODELS_DIR, once.
# Files already downloaded and verified are kept, so a restart does not download again. Status in $DIR/.status.
# Public Hugging Face files go through our relay https://hf.oneclickamd.ai first (D-20261127-20), hf-mirror.com second.
set -eu
dir=${DREAM_CIRCUIT_MODELS_DIR:-/workspace/dream-circuit-lap/models/qwen-image-2.1}
rev=${QWEN_IMAGE_REVISION:-aacf31a6d48e707f352ecba714cee0680da3479b}
mkdir -p "$dir"
echo "downloading (about 17 GB; started $(date -u +%H:%MZ))" > "$dir/.status"
grep -v '^#' /opt/dream-circuit-lap/models.txt | while read -r sha path; do
  f="$dir/$path"
  [ -f "$f.sha256" ] && [ "$(cat "$f.sha256")" = "$sha" ] && [ -f "$f" ] && continue
  u="Comfy-Org/Qwen-Image-2.1/resolve/$rev/$path"
  mkdir -p "$(dirname "$f")"
  python3 /opt/dream-circuit-lap/fetch.py file "$sha" "$f" "https://hf.oneclickamd.ai/$u" "https://hf-mirror.com/$u" \
    || { echo "failed: $path (see /tmp/dream-circuit-models.log); restart the instance or run fetch_models.sh again" > "$dir/.status"; exit 1; }
  echo "$sha" > "$f.sha256"
done
echo "ready" > "$dir/.status"
