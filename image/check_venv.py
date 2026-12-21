"""Verify the sealed Desktop environment without installing or changing it."""
import json
import os
import sys
from pathlib import Path

from pm.build_env import _all_extras_selection
from pm.packages import Venv
from tools.browser_use_cli import browser_exec_available


root = Path('/opt/hermes')
manifest = json.loads((root / 'manifest.json').read_text())
env = root / manifest['venv']
assert __debug__ and env == root / '.venv' == Path(sys.prefix)
site = root / manifest['runtime']['sitePackages']
assert (site / (site / 'hermes-agent.pth').read_text().strip()).resolve() == root
for name in ('hermes', 'hermes-agent', 'hermes-acp'):
    link = env / 'bin' / name
    assert link.resolve(strict=True) == (root / manifest['runtime']['commands'][name]).resolve(strict=True)
    assert os.access(link, os.X_OK) and not link.stat().st_mode & 0o022, name
facts = json.loads((root / 'tools/facts.json').read_text())['packages']['venv']
assert sorted(facts['extras']) == sorted(_all_extras_selection(root)), 'PM extras selection drift'
assert facts['stamp'] == Venv(root).expected_stamp(sorted(facts['extras']), plugin_dirs=[]), 'stale PM stamp'
assert browser_exec_available(), 'browser-harness is not available'
print('PASS Desktop sealed venv, launchers, browser and PM extras:', len(facts['extras']))
