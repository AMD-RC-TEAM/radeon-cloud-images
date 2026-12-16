#!/bin/bash
# ci-runner: the baked tools are there at their pinned versions, the venv imports what release.py needs, the start
# script downloads nothing, and the image runs as the runner user.
set -euo pipefail
[ "$(id -un)" = runner ] || { echo "FAIL: runs as $(id -un), not runner"; exit 1; }
echo "fbecbfd375b3686002c2e81d51c390172f5ffba3d6b47920d55342cb03f557af  /usr/local/bin/kubectl" | sha256sum -c -
kubectl version --client 2>/dev/null | grep -q 'v1.31.5' || { kubectl version --client; echo "FAIL: kubectl"; exit 1; }
crane version | grep -q '0.20.2' || { crane version; echo "FAIL: crane"; exit 1; }
[ "$(command -v python3)" = /opt/ci-venv/bin/python3 ] || { echo "FAIL: python3 is $(command -v python3)"; exit 1; }
python3 -c 'import yaml, requests; print("PyYAML", yaml.__version__, "requests", requests.__version__)'
! grep -nE 'curl|wget|pip3? install|get-pip|dl\.k8s|daocloud' /usr/local/bin/ci-runner-start.sh \
  || { echo "FAIL: the start script downloads"; exit 1; }
test -x /home/runner/run.sh
grep -q "disableUpdate = true" /usr/local/bin/ci-runner-start.sh || { echo "FAIL: start script does not disable self-update"; exit 1; }
jq -n '{agentName:"x"} | .disableUpdate = true' | grep -q disableUpdate
echo "SMOKE PASS"
