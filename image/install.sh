#!/bin/bash
set -euo pipefail
cd /opt/hermes
export PYTHONDONTWRITEBYTECODE=1 HERMES_NO_TELEMETRY=1
export HOME=/tmp HERMES_HOME=/tmp/checkhome XDG_CACHE_HOME=/tmp/cache
unset PYTHONOPTIMIZE
echo PATCH_CHECK_BEGIN
sha256sum -c /checks/before.sha256
git apply --no-index --whitespace=error /checks/tiers.patch
sha256sum -c /checks/after.sha256
chmod 0644 hermes_cli/models.py hermes_cli/inventory.py agent/codex_service_tiers.py agent/transports/codex.py
/opt/hermes/.venv/bin/python -Bu /checks/test_tiers.py
echo PATCH_CHECK_PASSED
