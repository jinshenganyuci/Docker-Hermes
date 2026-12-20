#!/usr/bin/env bash
# Run the test suite in short-lived containers. No deployment volumes or credentials.
set -euo pipefail
root=$(cd -- "$(dirname -- "$0")/.." && pwd -P)
image=${1:?pass the immutable Docker-Hermes or Desktop image including @sha256}
[[ $image =~ ^[a-zA-Z0-9./:_-]+@sha256:[a-f0-9]{64}$ ]] || exit 2
run=(docker run --rm --network none --cap-drop ALL --security-opt no-new-privileges
     --entrypoint /bin/bash -w /opt/hermes -v "$root:/extension:ro")
run+=(--user 10000:10000 --tmpfs /tmp:rw,mode=1777,size=512m
      -e HOME=/tmp -e HERMES_HOME=/tmp/wn-check -e HERMES_DISABLE_LAZY_INSTALLS=1
      -e WECHAT_NATIVE_TEST_HERMES=1 -e PYTHONPATH=/extension/plugin:/opt/hermes)
"${run[@]}" "$image" -ec '
    mkdir -p /tmp/wn-check
    for mode in off platform-off on; do
        .venv/bin/python -B /extension/tests/discovery_check.py "$mode"
    done
    exec .venv/bin/python -B -m unittest discover -v -s /extension/tests'
"${run[@]}" "$image" -ec 'exec .venv/bin/python -B -u /extension/tests/native_gateway_check.py'
