#!/usr/bin/env bash
# Run once per node with read-only A1 weights and an image-specific volume at /dst.
set -euo pipefail
export PATH=/opt/agents/bin:/opt/agents4/node24/bin:$PATH
cd /dst
test ! -e ready
test "$(df -B1 --output=avail . | tail -1)" -gt 30000000000
stage=$(mktemp -d /dst/.stage.XXXXXXXX)
trap 'rm -rf -- "$stage"' EXIT
mkdir /tmp/rc
cd /tmp/rc
tar xzf /opt/agents4/engine.tgz
# Keep the bundle's input checks for both shards, the drafter and the entire stage.
sed -i 's|/weights/a1-85a51187|/weights/gguf|g' prepare.sh
sed -i "s|/tmp/rc/trunk|$stage/trunk|g" split.sh
nice -n 15 bash prepare.sh

cd "$stage"
# Pin the generated files too. The pack manifest covers relative names and bytes.
find trunk-pack -type f -print0 | LC_ALL=C sort -z | xargs -0 sha256sum >pack.sha256
sha256sum -c - <<'HASHES'
669b6a058dc58f8e8c69c2ac5597c3fc0ce663fda92ce9901a6e1582fd5d7ab3  trunk.gguf
550b4cbfde3be6a98a2027996c2f42454570a8d166d29450d597797414f047db  pack.sha256
HASHES
echo '98b164a4-e3fd1a1' >version
cd /dst
mv -Tn "$stage" ready
# A concurrent publisher can win the rename. Never overwrite their cache.
test ! -d "$stage"
echo "Qwen4 cache ready"
