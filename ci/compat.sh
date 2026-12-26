#!/usr/bin/env bash
# Independent read-only probes. Only preflight.sh can report a repairable failure.
set -euo pipefail
cd "$(dirname -- "$0")/.."
: "${DESKTOP:?official Desktop tag and digest required}"
[[ $DESKTOP =~ ^docker.io/nousresearch/hermes-agent:v[0-9]+\.[0-9]+\.[0-9]+-desktop@sha256:[a-f0-9]{64}$ ]]
case ${1:-} in
    speed-patch) exec bash ci/preflight.sh ;;
    integrated-image) exec bash ci/build.sh ;;
    wechat-runtime|wechat-ui|wechat-cron|image-dependencies) gate=$1 ;;
    *) echo 'Unknown compatibility check' >&2; exit 2 ;;
esac
work=$(mktemp -d "${RUNNER_TEMP:-/tmp}/hermes-${gate}.XXXXXXXX")
trap 'rm -rf -- "$work"' EXIT
if [[ $gate == image-dependencies ]]; then
    # This target has neither the tiers patch nor the WeChat overlay.
    target="hermes-deps:${GITHUB_RUN_ID:-$$}-${GITHUB_RUN_ATTEMPT:-1}"
    docker build --progress=plain --target full --provenance=false --sbom=false \
        --build-arg "DESKTOP=$DESKTOP" --label "local.hermes.check=$gate" -t "$target" .
    docker run --rm --pull never --network none --user hermes --entrypoint /bin/bash \
        --tmpfs /opt/data:uid=10000,gid=10000,mode=0700 \
        --tmpfs /tmp/hermes-runtime:uid=10000,gid=10000,mode=0700 -i "$target" -s <smoke.sh
    echo "PASS $gate"
    exit 0
fi
locked="$work/verified"
bash ci/wechat-source.sh "$locked"
extension="$locked"
docker image inspect "$DESKTOP" >/dev/null 2>&1 || docker pull -q "$DESKTOP"
run=(docker run --rm --pull never --security-opt no-new-privileges --entrypoint /bin/bash -w /opt/hermes)
offline=("${run[@]}" --network none -v "$extension:/extension:ro" -v "$PWD/ci:/ci:ro")
if [[ $gate == wechat-ui ]]; then
    # Only pristine upstream code can resolve the frozen workspace online.
    if [[ -n ${WN_DEPS_DIR:-} ]]; then
        deps=$(cd "$WN_DEPS_DIR" && pwd -P)
        [[ -s $deps/deps.tar && $(cat "$deps/image") == "$DESKTOP" ]] || exit 2
    else
        deps=$work/deps
        mkdir "$deps"
        "${run[@]}" --tmpfs /opt/hermes/.build:rw,exec,size=2g -i -v "$deps:/assets" "$DESKTOP" -es <<'DEPS'
set -eu
if ! command -v pnpm >/dev/null; then
    mv manifest.json /tmp/unmodified-manifest
    HERMES_HOME=/tmp/pm /usr/local/bin/python3 -c 'from pm import ensure,installed_package;ensure("pnpm",explicit=True);print(installed_package("pnpm").binary)' >/tmp/pnpm-bootstrap
    mv /tmp/unmodified-manifest manifest.json
    export PATH="$(dirname "$(tail -n1 /tmp/pnpm-bootstrap)"):$PATH"
fi
node apps/desktop/scripts/build-webapp.mjs --deps-only
cp -L "$(command -v pnpm)" /assets/pnpm
tar -C .build/webapp-workspace -cf /assets/deps.tar .
DEPS
    fi
    "${offline[@]}" --tmpfs /opt/hermes/.build:rw,exec,size=2g -v "$deps:/deps:ro" \
        "$DESKTOP" /ci/check-ui.sh
    echo "PASS $gate"
    exit 0
fi
# Only mount the host files exercised by this gate. The image build
# regenerates and verifies the complete overlay against the same digest.
case $gate in
    wechat-cron)
        group=cron
        paths=(cron/jobs.py cron/job_definition.py cron/scheduler_delivery.py hermes_cli/web_server_cron.py
               cron/delivery_outcome.py tools/cronjob_consent.py tools/cronjob_tools.py)
        ;;
    wechat-runtime)
        group=projects
        paths=(gateway/session_recovery.py tui_gateway/methods_projects.py)
        offline+=(-v "$locked:/locked:ro" -v "$PWD/wechat-native.lock.json:/wechat-native.lock.json:ro")
        ;;
esac
mkdir "$work/output"
"${offline[@]}" --user "$(id -u):$(id -g)" --cap-drop ALL -v "$work/output:/output" \
    "$DESKTOP" -ec 'python3 -B /extension/runtime/cron_patch.py /opt/hermes /output --only "$1"' _ "$group"
[[ $(find "$work/output" -type f | wc -l) == "${#paths[@]}" ]]
for path in "${paths[@]}"; do
    [[ -s $work/output/$path && ! -L $work/output/$path ]]
    offline+=(--mount "type=bind,src=$work/output/$path,dst=/opt/hermes/$path,readonly")
done
"${offline[@]}" --user 10000:10000 --cap-drop ALL --tmpfs /tmp:rw,mode=1777,size=512m \
    -e HOME=/tmp -e HERMES_HOME=/tmp/wn-check -e HERMES_DISABLE_LAZY_INSTALLS=1 \
    -e WN_CRON_HOME=owner -e WN_DELIVERY_SCOPE=owner_only -e WECHAT_NATIVE_TEST_HERMES=1 \
    -e PYTHONPATH=/extension/plugin:/opt/hermes -e WN_TEST_IMAGE_MODE=external -e GATE="$gate" "$DESKTOP" -ec '
    mkdir -p /tmp/wn-check
    if [[ $GATE == wechat-runtime ]]; then
        .venv/bin/python -I -B /ci/check_update.py external
        for mode in off platform-off on; do
            .venv/bin/python -B /extension/tests/discovery_check.py "$mode"
        done
    fi
    exec .venv/bin/python -B /ci/check_wechat.py "$GATE"'
