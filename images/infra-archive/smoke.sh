#!/bin/sh
# infra-archive: the archive tools run (a round trip through tar | zstd | gpg and back, symmetric and public-key),
# and no network client is present.
set -eu
python3 -c 'import hashlib, json, tarfile; print("python3", __import__("sys").version.split()[0])'
zstd --version; gpg --version | head -1; tar --version | head -1; sha256sum --version | head -1
# Runs as the image's user (65534), as the archive Job does, with the image's GNUPGHOME.
[ "$(id -u)" = 65534 ] || { echo "FAIL: running as uid $(id -u), expected 65534"; exit 1; }
# gnupg-dirmngr is fully removed, including its libexec helper
if find / -xdev \( -name 'dirmngr*' \) 2>/dev/null | grep -q .; then find / -xdev -name 'dirmngr*' 2>/dev/null; echo "FAIL: dirmngr files left"; exit 1; fi
# No network client beyond busybox's built-in applets (links to /bin/busybox; network access is blocked by the Job).
for t in curl wget nc ssh scp rsync telnet ftpget dirmngr; do
  p=$(command -v "$t" || true); [ -z "$p" ] && continue
  [ "$(readlink -f "$p")" = /bin/busybox ] || { echo "FAIL: $t is present ($p)"; exit 1; }
done
d=$(mktemp -d); cd "$d"; echo "GNUPGHOME=$GNUPGHOME"; mkdir src; head -c 1048576 /dev/urandom > src/blob; echo hello > src/note
printf 'smoke-passphrase' > pw
tar -cf - src | zstd -q -3 | gpg --batch --yes --pinentry-mode loopback --passphrase-file pw --symmetric --cipher-algo AES256 -o a.tar.zst.gpg
mkdir out; gpg --batch --pinentry-mode loopback --passphrase-file pw -d a.tar.zst.gpg 2>/dev/null | zstd -dq | tar -xf - -C out --strip-components=1
cmp src/blob out/blob && cmp src/note out/note
echo "round trip ok ($(stat -c %s a.tar.zst.gpg) B encrypted)"
# Public-key encryption, as the archive Job uses it (zstd | gpg -e -r <recipient>), with a throwaway key made here.
gpg --batch --pinentry-mode loopback --passphrase '' --quick-gen-key 'smoke <smoke@invalid>' default default never 2>/dev/null
echo test | zstd -3 -q -c | gpg --batch --quiet --trust-model always --compress-algo none -e -r smoke@invalid > t.gpg
test -s t.gpg
[ "$(gpg --batch --quiet --pinentry-mode loopback --passphrase '' -d t.gpg 2>/dev/null | zstd -dq)" = test ]
echo "public-key encrypt/decrypt ok"
echo "SMOKE PASS"
