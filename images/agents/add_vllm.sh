#!/bin/sh
# Install vLLM 0.33.0 for ROCm 7.2 into its own venv, /opt/vllm, after strata (add_strata.sh) and without changing it:
#   - the system libraries torch links that the base lacks come from the Ubuntu archive only (add_packages.sh);
#   - the eight vLLM ROCm wheels (vllm-wheels.txt) are fetched and sha256-checked, then installed with --no-deps,
#     together with every PyPI dependency pinned in requirements-vllm.txt (--no-deps as well);
#   - nothing is written to /opt/rocm, /opt/strata or /opt/b0, and no LD_LIBRARY_PATH is set: torch finds ROCm via
#     its RUNPATH (/opt/rocm/lib) and the system loader, the same ROCm 7.2.1 libraries strata uses;
#   - the RDNA3 attention default of images/vllm (rc_vllm_defaults.py, .pth) goes into this venv only.
# It ends by checking that strata still resolves exactly the libraries recorded in /opt/b0/libs.before.
# VLLM_WHEELS_MIRROR (build arg, optional): a copy of the wheel folder to try before wheels.vllm.ai.
set -eu
R=/tmp/rc
V=/opt/vllm
# libmpi.so.40 / libmpi_cxx.so.40 (torch), libjpeg.so.8 (torchvision), libnuma.so.1 and libgomp.so.1 (torch).
# libdw.so.1 (torch, vLLM, aiter, flash-attn) is installed in the Dockerfile's step 1, before strata: see there.
# OpenMPI without UCX. Ubuntu 24.04's libopenmpi3t64 depends on libucx0, and libucx0 on libamdhip64-5: installing it
# brought in Ubuntu's own ROCm 5/6 (libamdhip64-5, libhsa-runtime64-1, libamd-comgr2, clang/llvm 17; 118 MB) and
# removed rocm-dev (CI 12-02). libmpi.so.40 and libmpi_cxx.so.40, the two torch links, do not link UCX; only OpenMPI's
# UCX transport plugins do, and nothing here runs MPI. So an empty package stands in for libucx0 (held), and the real
# one is never installed.
stub=$(mktemp -d)
mkdir -p "$stub/DEBIAN"
printf '%s\n' "Package: libucx0" "Version: 1.16.0+ds-5ubuntu1+rc.none" "Architecture: amd64" \
    "Maintainer: radeon-cloud-images" "Description: empty stand-in for libucx0 (radeon-cloud-images agents)" \
    " OpenMPI's UCX transport is not used; the real libucx0 pulls in Ubuntu's ROCm." > "$stub/DEBIAN/control"
dpkg-deb --build "$stub" $R/libucx0-none.deb >/dev/null
dpkg -i $R/libucx0-none.deb
apt-mark hold libucx0
rm -rf "$stub" $R/libucx0-none.deb
sh $R/add_packages.sh libopenmpi3t64 libjpeg-turbo8 libnuma1 libgomp1
python3 -m venv $V
$V/bin/pip install --no-cache-dir --no-deps --require-hashes -r $R/requirements-vllm.txt
WHEELS=https://wheels.vllm.ai/rocm/4ba787ec9959e566d3b587a796dff07673324da5/rocm72-wheels
mkdir -p $R/wheels
grep -v '^#' $R/vllm-wheels.txt | while read -r sha file; do
    url=$(printf '%s' "$file" | sed 's/+/%2B/g')
    python3 $R/fetch.py file "$sha" "$R/wheels/$file" ${VLLM_WHEELS_MIRROR:+"${VLLM_WHEELS_MIRROR%/}/$url"} "$WHEELS/$url"
    $V/bin/pip install --no-cache-dir --no-deps "$R/wheels/$file"
    rm -f "$R/wheels/$file"
done
SP=$($V/bin/python -c "import sysconfig; print(sysconfig.get_paths()['purelib'])")
install -m 644 $R/rc_vllm_defaults.py $R/rc_vllm_defaults.pth "$SP"/
$V/bin/pip check
# Every native library of torch, vLLM, triton, flash-attn and aiter finds the system and ROCm libraries it links.
# Extensions link torch's own libraries without a path to them (torch is imported first), so for this check only
# the packages' own library folders are added to the search path.
libs=$(find "$SP/torch" "$SP/vllm" "$SP/triton" "$SP/aiter" "$SP/aiter_meta" "$SP"/flash_attn* -name '*.so*' -type f 2>/dev/null)
dirs=$(printf '%s\n' "$libs" | xargs -n1 dirname | sort -u | paste -sd:)
missing=$(printf '%s\n' "$libs" | while read -r f; do
    LD_LIBRARY_PATH="$dirs" ldd "$f" 2>/dev/null | grep "not found" | sed "s|^|$f: |"; done | sort -u)
[ -z "$missing" ] || { echo "$missing"; echo "add_vllm.sh: unresolved libraries" >&2; exit 1; }
# One ROCm: the base's 7.2.1 under /opt/rocm. rocm-dev is still installed, no Ubuntu ROCm package came in, and no
# library of torch, vLLM, triton, flash-attn or aiter resolves a HIP, HSA, comgr or rocBLAS-family library from the
# system's /usr/lib or /lib (the Ubuntu ROCm packages put theirs there under the same names).
dpkg-query -W -f='${Status}' rocm-dev 2>/dev/null | grep -q "install ok installed" \
    || { echo "add_vllm.sh: rocm-dev is no longer installed" >&2; exit 1; }
ubuntu_rocm=$(dpkg-query -W -f='${Package} ${Status}\n' 2>/dev/null | awk '/install ok installed/ {print $1}' \
    | grep -E '^(libamdhip64-[0-9]|libhsa-runtime64-[0-9]|libhsakmt[0-9]|libamd-comgr[0-9]|librocblas[0-9]|libhipblas[0-9]|librocm-smi64-[0-9]|rocm-device-libs-[0-9])' || true)
[ -z "$ubuntu_rocm" ] || { echo "$ubuntu_rocm"; echo "add_vllm.sh: Ubuntu's ROCm packages are installed" >&2; exit 1; }
system_rocm=$(printf '%s\n' "$libs" | while read -r f; do
    LD_LIBRARY_PATH="$dirs" ldd "$f" 2>/dev/null | awk '$2 == "=>" && $3 ~ /^\// {print $1, $3}' \
    | grep -E '^(libamdhip64|libhsa-runtime64|libhsakmt|libamd_comgr|librocblas|libhipblas|libhipblaslt|libMIOpen|librocm_smi64|librccl)' \
    | grep -E ' /(usr/)?lib/' | sed "s|^|$f: |"; done | sort -u)
[ -z "$system_rocm" ] || { echo "$system_rocm"; echo "add_vllm.sh: ROCm libraries resolved outside /opt/rocm" >&2; exit 1; }
echo "add_vllm.sh: one ROCm (rocm-dev $(dpkg-query -W -f='${Version}' rocm-dev)); no Ubuntu ROCm package; none from /usr/lib"
# strata is unchanged: same libraries, same files.
ldd /opt/b0/current/bin/strata | awk '$2 == "=>" && $3 ~ /^\// {print $1, $3}' | while read -r name path; do
    echo "$name $(readlink -f "$path") $(sha256sum "$(readlink -f "$path")" | cut -d' ' -f1)"
done > $R/libs.after
diff /opt/b0/libs.before $R/libs.after || { echo "add_vllm.sh: the vLLM layer changed what strata loads" >&2; exit 1; }
$V/bin/python -c "import importlib.metadata as m; print('vllm', m.version('vllm'), 'torch', m.version('torch'))"
rm -rf $R/wheels $R/libs.after /root/.cache
echo "add_vllm.sh: vLLM installed in $V; strata's libraries unchanged"
