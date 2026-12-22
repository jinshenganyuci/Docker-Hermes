"""Reject silent skips in the real plugin+Gateway suite, on the selected release."""
from pathlib import Path
import re
import sys


def verify(image, log):
    runs = re.findall(r'^Ran (\d+) tests in ', log, re.M)
    gateway = re.findall(r'^PASS: real gateway,.*$', log, re.M)
    if len(runs) != 1 or int(runs[0]) < 440 or len(gateway) != 1:
        raise ValueError('Incomplete integration or Gateway suite')
    lines = log.splitlines()
    for marker in (
        'PASS real MCP draft with managed owner and no dispatch',
        'PASS real MCP signed dynamic Cron and duplicate retry',
        'PASS real MCP owner stdio and live revocation',
        'PASS delegated child identity isolated from GUI and Cron via native and MCP tools',
        'PASS scheduled Telegram check TG_DYNAMIC_REPEAT updated',
        'PASS scheduled Telegram check TG_DYNAMIC_REPEAT silent',
    ):
        if lines.count(marker) != 1:
            raise ValueError(f'Missing or repeated integration check: {marker}')
    if not all(term in gateway[0] for term in ('native project filing', 'slow-turn progress', 'profile boundaries')):
        raise ValueError('Missing native project, progress or profile integration evidence')
    results = re.findall(r'^(?:OK|FAILED)(?: \(.*\))?$', log, re.M)
    if results != ['OK'] or re.search(r'^test_\w+ .*? \.\.\. (?:skipped|expected failure|unexpected success)', log, re.M):
        raise ValueError('The full Gateway suite must pass without skips')
    print('PASS checked Gateway integration:', runs[0], 'tests, no skips on', image)


if __name__ == '__main__':
    image, path = sys.argv[1:]
    verify(image, Path(path).read_text())
