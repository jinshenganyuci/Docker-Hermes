#!/usr/bin/env bash
set -euo pipefail
: "${ARCH:?}" "${DESKTOP:?}" "${VERSION:?}" "${DIGEST:?}" "${GITHUB_SHA:?}" "${GITHUB_REPOSITORY:?}" "${RUNNER_TEMP:?}"
case "$ARCH:$(uname -m)" in amd64:x86_64|arm64:aarch64) ;; *) exit 1;; esac
target="hermes-ci:${ARCH}"
log="$RUNNER_TEMP/build.log"
export DOCKER_BUILDKIT=1
if ! docker build --platform "linux/$ARCH" --pull --progress=plain --provenance=false --sbom=false \
      --build-arg "DESKTOP=$DESKTOP" --build-arg "SOURCE=https://github.com/$GITHUB_REPOSITORY" \
      --build-arg "REVISION=$GITHUB_SHA" --build-arg "UPSTREAM_VERSION=$VERSION" \
      --build-arg "UPSTREAM_DIGEST=$DIGEST" -t "$target" . 2>&1 | tee "$log"; then
    if grep -q ' PATCH_CHECK_BEGIN$' "$log" && ! grep -q ' PATCH_CHECK_PASSED$' "$log"; then
        tail -c 32768 "$log" >"$RUNNER_TEMP/tiers-check.log"
    fi
    exit 1
fi
test "$(docker image inspect "$target" -f '{{.Architecture}}')" = "$ARCH"
opts=(--rm --network none --tmpfs /opt/data:uid=10000,gid=10000,mode=0700
      --tmpfs /tmp/hermes-runtime:uid=10000,gid=10000,mode=0700 --user hermes)
docker run "${opts[@]}" --entrypoint sha256sum -i "$target" -c - <image/after.sha256
docker run "${opts[@]}" --entrypoint /bin/bash -i "$target" -s < smoke.sh
if ! docker run "${opts[@]}" -e TEST_IN_RAM=1 --entrypoint python -i "$target" -Bu - \
    <image/test_tiers.py >"$RUNNER_TEMP/runtime.log" 2>&1; then
    cp "$RUNNER_TEMP/runtime.log" "$RUNNER_TEMP/tiers-check.log"
    exit 1
fi
grep -Fx 'PASS mock HTTP 216 requests, 9 models' "$RUNNER_TEMP/runtime.log"
grep -Fx VERIFIED "$RUNNER_TEMP/runtime.log"
# Keep extension failures out of the speed-only repair path.
echo WECHAT_NATIVE_CHECK_BEGIN
bash extensions/wechat-native/scripts/check.sh --local-image "$target"
echo WECHAT_NATIVE_CHECK_PASSED
echo "Validated linux/$ARCH at $DIGEST"
