#!/usr/bin/env bash
# Only run in a disposable --network none Desktop filesystem.
set -euo pipefail
cd /opt/hermes
if [[ -x /deps/pnpm ]]; then export PATH=/deps:$PATH; fi
python3 -B /extension/ui/apply.py apps/desktop
python3 -B /extension/ui/apply.py apps/desktop
node --test /extension/ui/wechat-routes.test.mjs
cp /extension/ui/{WechatNative,WechatRoomBadge}.test.tsx apps/desktop/src/app/messaging/
mkdir -p .build/webapp-workspace
tar --no-same-owner -xf /deps/deps.tar -C .build/webapp-workspace
node apps/desktop/scripts/build-webapp.mjs --deps-only --no-install
cd .build/webapp-workspace
cmp apps/desktop/src/app/messaging/WechatNative.tsx /extension/ui/WechatNative.tsx
cmp apps/desktop/src/app/messaging/WechatNative.test.tsx /extension/ui/WechatNative.test.tsx
for component in WechatRoomBadge.tsx WechatRoomBadge.test.tsx wechat-scope.ts wechat-room.css; do
    cmp "apps/desktop/src/app/messaging/$component" "/extension/ui/$component"
done
cp /opt/hermes/scripts/vitest-worker-slots.mjs scripts/
CI=1 pnpm --dir apps/desktop exec vitest run --project ui src/app/messaging/{WechatNative,WechatRoomBadge}.test.tsx \
    --reporter=default --reporter=json --outputFile.json=/tmp/pairing.json
python3 -B - <<'PY'
import json
from pathlib import Path
r = json.loads(Path('/tmp/pairing.json').read_bytes())
cases = [case for suite in r['testResults'] for case in suite['assertionResults']]
assert r['success'] and len(cases) == r['numTotalTests'] == r['numPassedTests']
assert all(test['status'] == 'passed' for test in cases)
suites = {Path(row['name']).name: row['assertionResults'] for row in r['testResults']}
assert len(r['testResults']) == 2 and set(suites) == {'WechatNative.test.tsx', 'WechatRoomBadge.test.tsx'}
for file, minimum, label in [('WechatNative.test.tsx', 23, 'pairing, progress and delivery'), ('WechatRoomBadge.test.tsx', 5, 'room badge')]:
    count = len(suites[file])
    assert count >= minimum, (file, count)
    print('PASS', count, 'React', label, 'tests, no skips')
PY
