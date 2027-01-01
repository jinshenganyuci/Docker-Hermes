#!/usr/bin/env bash
# Only run in a disposable --network none Desktop filesystem.
set -euo pipefail
cd /opt/hermes
if [[ -x /deps/pnpm ]]; then export PATH=/deps:$PATH; fi
python3 -B /extension/ui/apply.py apps/desktop
python3 -B /extension/ui/apply.py apps/desktop
node --test /extension/ui/wechat-routes.test.mjs
cp /extension/ui/{WechatNative,WechatRoomBadge}.test.tsx apps/desktop/src/app/messaging/
cp /extension/ui/WechatRoutine.test.tsx apps/desktop/src/app/routines/
mkdir -p .build/webapp-workspace
tar --no-same-owner -xf /deps/deps.tar -C .build/webapp-workspace
node apps/desktop/scripts/build-webapp.mjs --deps-only --no-install
cd .build/webapp-workspace
cmp apps/desktop/src/app/messaging/WechatNative.tsx /extension/ui/WechatNative.tsx
cmp apps/desktop/src/app/messaging/WechatNative.test.tsx /extension/ui/WechatNative.test.tsx
for component in WechatGroups.tsx WechatRoomBadge.tsx WechatRoomBadge.test.tsx wechat-scope.ts wechat-room.css; do
    cmp "apps/desktop/src/app/messaging/$component" "/extension/ui/$component"
done
for component in WechatRoutine.tsx WechatRoutine.test.tsx wechat-routes.ts; do
    cmp "apps/desktop/src/app/routines/$component" "/extension/ui/$component"
done
cp /opt/hermes/scripts/vitest-worker-slots.mjs scripts/
CI=1 pnpm --dir apps/desktop exec vitest run --project ui src/app/messaging/{WechatNative,WechatRoomBadge}.test.tsx \
    src/app/routines/WechatRoutine.test.tsx --reporter=default --reporter=json --outputFile.json=/tmp/pairing.json
python3 -B - <<'PY'
import json
from pathlib import Path
r = json.loads(Path('/tmp/pairing.json').read_bytes())
cases = [case for suite in r['testResults'] for case in suite['assertionResults']]
assert r['success'] and len(cases) == r['numTotalTests'] == r['numPassedTests']
assert all(test['status'] == 'passed' for test in cases)
suites = {Path(row['name']).name: row['assertionResults'] for row in r['testResults']}
expected = {
    'WechatNative.test.tsx': (45, 'pairing, updates, progress, delivery and groups'),
    'WechatRoomBadge.test.tsx': (5, 'room badge'),
    'WechatRoutine.test.tsx': (4, 'routines'),
}
assert len(r['testResults']) == len(expected) and suites.keys() == expected.keys()
for file, (minimum, label) in expected.items():
    count = len(suites[file])
    assert count >= minimum, (file, count)
    print('PASS', count, 'React', label, 'tests, no skips')
assert 'refreshes agent names after a friend binding succeeds' in {
    case['title'] for case in suites['WechatNative.test.tsx']
}, 'Missing friend binding refresh UI coverage'
updates = [case for case in suites['WechatNative.test.tsx']
           if 'WeChat Native version management' in case['ancestorTitles']]
assert len(updates) >= 9, 'Missing plugin update or recovery UI coverage'
print('PASS', len(updates), 'plugin version management tests within WechatNative')
groups = [case for case in suites['WechatNative.test.tsx']
          if 'Dedicated WeChat group profiles' in case['ancestorTitles']]
assert len(groups) >= 7, 'Missing dedicated WeChat group profile UI coverage'
assert {'links owner resources without exposing credentials',
        'allows model changes and revocation while the phone is offline, without a new grant',
        'saves manual connections with a separate approval'} <= {case['title'] for case in groups}
print('PASS', len(groups), 'dedicated WeChat group profile tests within WechatNative')
PY
