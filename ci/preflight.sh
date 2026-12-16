#!/usr/bin/env bash
set -euo pipefail
: "${DESKTOP:?missing official desktop ref}"
[[ $DESKTOP =~ ^docker.io/nousresearch/hermes-agent:v[0-9]+\.[0-9]+\.[0-9]+-desktop@sha256:[a-f0-9]{64}$ ]]
docker pull -q "$DESKTOP"
out="${RUNNER_TEMP:-/tmp}/tiers-check.log"
if timeout 8m docker run --rm --network none --cap-drop ALL --security-opt=no-new-privileges \
    --tmpfs /tmp --tmpfs /opt/data --user 0 --mount "type=bind,src=$PWD/image,dst=/checks,readonly" \
    --entrypoint bash "$DESKTOP" /checks/install.sh >"$out" 2>&1; then
    grep -Fxq 'PASS mock HTTP 216 requests, 9 models' "$out"
    grep -Fxq 'PATCH_CHECK_PASSED' "$out"
    grep -E '^PASS |^VERIFIED' "$out" | cut -c1-145
else
    rc=$?
    if grep -Fxq PATCH_CHECK_BEGIN "$out" && [[ $rc != 124 && $rc != 125 && $rc != 137 ]]; then
        echo 'repairable=true' >>"${GITHUB_OUTPUT:-/dev/null}"
    fi
    echo 'Desktop preflight failed. No image can be published.'
    exit 1
fi
