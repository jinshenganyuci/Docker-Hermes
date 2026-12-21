#!/usr/bin/env bash
set -euo pipefail
: "${1:?verified output directory required}"
source_args=()
if [[ -e ci/source/wechat-native.tar.gz || -L ci/source/wechat-native.tar.gz ]]; then
    source_args+=(--archive ci/source/wechat-native.tar.gz)
fi
python3 -I -B ci/fetch_wechat_native.py "${source_args[@]}" --output "$1"
