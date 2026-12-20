#!/usr/bin/env bash
# Run the test suite in short-lived containers. No deployment volumes or credentials.
set -euo pipefail
root=$(cd -- "$(dirname -- "$0")/.." && pwd -P)
image=${1:?pass the immutable Docker-Hermes or Desktop image including @sha256}
[[ $image =~ ^[a-zA-Z0-9./:_-]+@sha256:[a-f0-9]{64}$ ]] || exit 2
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
run=(docker run --rm --network none --cap-drop ALL --security-opt no-new-privileges
     --entrypoint /bin/bash -w /opt/hermes -v "$root:/extension:ro")
"${run[@]}" --user "$(id -u):$(id -g)" -v "$work:/output" "$image" -ec '
    python3 -B /extension/runtime/cron_patch.py /opt/hermes /output
    node --test /extension/ui/wechat-routes.test.mjs'
for path in cron/jobs.py cron/job_definition.py cron/scheduler_delivery.py hermes_cli/web_server_cron.py; do
    run+=(-v "$work/$path:/opt/hermes/$path:ro")
done
run+=(-e WN_CRON_HOME=owner -e WN_DELIVERY_SCOPE=owner_only)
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
