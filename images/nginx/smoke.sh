#!/bin/bash
# nginx: the expected version, and the stock configuration passes `nginx -t`.
set -euo pipefail
nginx -v 2>&1 | tee /tmp/v; grep -q 'nginx/1.30.8' /tmp/v
nginx -t
echo "SMOKE PASS"
