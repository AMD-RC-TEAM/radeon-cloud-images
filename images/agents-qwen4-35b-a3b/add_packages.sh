#!/bin/sh
# add_packages.sh <package>...: apt-install Ubuntu packages from the distribution archive only, as add_openssh.sh does.
# A ROCm base image also lists repo.radeon.com (ROCm and amdgpu, pinned at priority 600); this script never reads those
# lists, so an install here cannot pull or upgrade a ROCm package (strata runs on exactly the base's ROCm 7.2.1).
# The same file in images/agents-cpu and images/agents-qwen38-flash-next (tools/check_agents_shared.py).
# APT_MIRROR (build arg): an Ubuntu mirror reachable from the build cluster.
# --no-remove: an install that would remove a package fails instead (12-02: OpenMPI's dependencies removed rocm-dev).
set -eu
[ $# -gt 0 ] || { echo "usage: add_packages.sh <package>..." >&2; exit 2; }
src=/etc/apt/sources.list
[ -r /etc/apt/sources.list.d/ubuntu.sources ] && src=/etc/apt/sources.list.d/ubuntu.sources
tmpd=$(mktemp -d)
tmp="$tmpd/$(basename "$src")"   # keep the extension: apt reads *.sources (deb822) and *.list differently
cp "$src" "$tmp"
if [ -n "${APT_MIRROR:-}" ]; then
    sed -i -e "s@//[a-z.]*archive.ubuntu.com@//${APT_MIRROR}@g" -e "s@//security.ubuntu.com@//${APT_MIRROR}@g" "$tmp"
fi
export DEBIAN_FRONTEND=noninteractive
opts="-o Dir::Etc::sourcelist=$tmp -o Dir::Etc::sourceparts=-"
apt-get $opts update
apt-get $opts install -y --no-install-recommends --no-remove "$@"
rm -rf /var/lib/apt/lists/* "$tmpd"
echo "add_packages.sh: installed $*"
