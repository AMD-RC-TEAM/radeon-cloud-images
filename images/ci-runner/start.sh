#!/usr/bin/env bash
# Runner for AMD-RC-TEAM/radeon-cloud-images only (D-20261112-28). Registered once; the registration lives in /state.
# Everything it needs is in the image (images/ci-runner), so it starts with no downloads.
set -euo pipefail
cd /home/runner
cp /state/runner .runner; cp /state/credentials .credentials; cp /state/credentials_rsaparams .credentials_rsaparams
chmod 600 .credentials .credentials_rsaparams
# No self-update: the runner stays on the image's version (2.337.0); a bump is a reviewed image change. The listener
# reads disableUpdate from .runner (normally set by config.sh --disableupdate at registration).
jq '.disableUpdate = true' .runner > .runner.tmp && mv .runner.tmp .runner
export PATH=/opt/ci-venv/bin:/usr/local/bin:$PATH
exec ./run.sh
