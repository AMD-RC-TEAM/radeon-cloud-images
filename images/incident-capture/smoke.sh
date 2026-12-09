#!/bin/bash
# incident-capture: the pinned py-spy is at its fixed path with the pinned sha256, and `py-spy dump --nonblocking`
# reads the Python stack of a running process without stopping it.
set -euo pipefail
p=/usr/local/bin/py-spy
echo "a942634cb227b4e7104a2236462534c0ac4613e503f8a0e89a91e95ade0a7beb  $p" | sha256sum -c -
[ "$($p --version)" = "py-spy 0.4.4" ] || { echo "FAIL: $($p --version)"; exit 1; }
# Yama (ptrace_scope 1) lets only an ancestor read another process; py-spy is a sibling here, so the target allows any
# tracer (PR_SET_PTRACER_ANY). In real captures rc-ops' Job reads host pids with CAP_SYS_PTRACE instead.
python3 -c 'import ctypes, time
ctypes.CDLL(None).prctl(0x59616d61, ctypes.c_ulong(-1), 0, 0, 0)
def rc_smoke_marker():
    time.sleep(120)
rc_smoke_marker()' &
pid=$!
sleep 3
$p dump --nonblocking --pid "$pid" > /tmp/dump.txt 2>&1 || { cat /tmp/dump.txt; echo "FAIL: py-spy dump"; kill $pid; exit 1; }
cat /tmp/dump.txt
# Match the stack line ("    rc_smoke_marker (<string>:N)"), not the "Process <pid>: <cmdline>" header, which also
# contains the name because it is in the -c source.
grep -qE '^[[:space:]]+rc_smoke_marker \(<string>:[0-9]+\)$' /tmp/dump.txt \
  || { echo "FAIL: no rc_smoke_marker stack frame in the dump"; kill $pid; exit 1; }
kill -0 $pid || { echo "FAIL: the process died"; exit 1; }
kill $pid
# the capture script's own tools are still there
command -v amd-smi || command -v rocm-smi
python3 -c 'import torch; print("torch", torch.__version__)'
echo "SMOKE PASS"
