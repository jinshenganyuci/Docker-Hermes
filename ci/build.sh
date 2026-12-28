#!/usr/bin/env bash
set -euo pipefail
: "${ARCH:?}" "${DESKTOP:?}" "${VERSION:?}" "${DIGEST:?}" "${GITHUB_SHA:?}" "${GITHUB_REPOSITORY:?}" "${RUNNER_TEMP:?}"
[[ "$ARCH:$(uname -m)" == amd64:x86_64 ]] || { echo "Requires native linux/amd64" >&2; exit 1; }
target="hermes-ci:${ARCH}"
metadata=()
# Allow isolated local CI rehearsals without replacing another job's tag.
if [[ -z ${GITHUB_ACTIONS:-} && -n ${HERMES_LOCAL_IMAGE:-} ]]; then
    [[ $HERMES_LOCAL_IMAGE =~ ^[a-z0-9-]+:[a-z0-9._-]+$ ]]
    target=$HERMES_LOCAL_IMAGE
    # A Debian release uses the same immutable OCI labels as Actions. Local
    # rehearsals add disposable labels to simplify task-scoped cleanup.
    if [[ ${DEBIAN_AMD64:-} != "$DIGEST" ]]; then
        metadata+=(--label "local.hermes.check=integrated-image" --label "local.hermes.test=$target")
    else
        [[ $ARCH == amd64 && $DESKTOP == *@"$DIGEST" ]]
    fi
fi
log="$RUNNER_TEMP/build.log"
export DOCKER_BUILDKIT=1
extension="$RUNNER_TEMP/wechat-native-verified"
bash ci/wechat-source.sh "$extension"
docker build "${metadata[@]}" --platform "linux/$ARCH" --pull --progress=plain --provenance=false --sbom=false \
      --build-arg "DESKTOP=$DESKTOP" --build-arg "SOURCE=https://github.com/$GITHUB_REPOSITORY" \
      --build-arg "REVISION=$GITHUB_SHA" --build-arg "UPSTREAM_VERSION=$VERSION" \
      --build-arg "UPSTREAM_DIGEST=$DIGEST" -t "$target" . 2>&1 | tee "$log"
test "$(docker image inspect "$target" -f '{{.Architecture}}')" = "$ARCH"
opts=(--rm --network none --tmpfs /opt/data:uid=10000,gid=10000,mode=0700
      --tmpfs /tmp/hermes-runtime:uid=10000,gid=10000,mode=0700 --user hermes)
docker run "${opts[@]}" --entrypoint sha256sum -i "$target" -c - <image/after.sha256
docker run "${opts[@]}" --entrypoint /bin/bash -i "$target" -s < smoke.sh
docker run "${opts[@]}" -e TEST_IN_RAM=1 --entrypoint python -i "$target" -Bu - \
    <image/test_tiers.py >"$RUNNER_TEMP/runtime.log" 2>&1
grep -Fx 'PASS mock HTTP 216 requests, 9 models' "$RUNNER_TEMP/runtime.log"
grep -Fx VERIFIED "$RUNNER_TEMP/runtime.log"
# Keep extension failures out of the speed-only repair path.
echo WECHAT_NATIVE_CHECK_BEGIN
docker run "${opts[@]}" --entrypoint cat "$target" /opt/hermes/wechat-native.lock.json | cmp wechat-native.lock.json -
python3 -I -B ci/fetch_wechat_native.py --verify "$extension"
docker run --rm --network none --pull never --user hermes --cap-drop ALL --security-opt no-new-privileges \
    --tmpfs /opt/data:uid=10000,gid=10000,mode=0700 --tmpfs /tmp:rw,mode=1777,size=512m \
    -e HOME=/tmp -e HERMES_HOME=/tmp/wn-check -e HERMES_DISABLE_LAZY_INSTALLS=1 \
    -v "$extension:/extension:ro" -v "$PWD/ci:/ci:ro" --entrypoint /opt/hermes/.venv/bin/python \
    "$target" -I -B /ci/check_update.py builtin
checks=$(mktemp -d "$RUNNER_TEMP/wn-checks.XXXXXXXX")
python3 -I -B ci/wechat_checks.py "$extension" "$checks"
bash "$checks/extensions/wechat-native/scripts/check.sh" --local-image "$target" 2>&1 | tee "$RUNNER_TEMP/wechat-integration.log"
python3 -I -B ci/check_integration.py "$target" "$RUNNER_TEMP/wechat-integration.log"
echo WECHAT_NATIVE_CHECK_PASSED
echo "Validated linux/$ARCH at $DIGEST"
