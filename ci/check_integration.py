"""Reject silent skips in the real plugin+Gateway suite, on the selected release."""
from pathlib import Path
import re
import sys


def verify(image, log):
    runs = re.findall(r'^Ran (\d+) tests in ', log, re.M)
    gateway = re.findall(r'^PASS: real gateway,.*$', log, re.M)
    if len(runs) != 1 or int(runs[0]) < 372 or len(gateway) != 1:
        raise ValueError('Incomplete integration or Gateway suite')
    if log.splitlines().count('PASS real MCP draft with managed owner and no dispatch') != 1:
        raise ValueError('Missing or repeated managed-owner MCP draft check')
    if not all(term in gateway[0] for term in ('native project filing', 'slow-turn progress', 'profile boundaries')):
        raise ValueError('Missing native project, progress or profile integration evidence')
    results = re.findall(r'^(?:OK|FAILED)(?: \(.*\))?$', log, re.M)
    if results != ['OK'] or re.search(r'^test_\w+ .*? \.\.\. (?:skipped|expected failure|unexpected success)', log, re.M):
        raise ValueError('The full Gateway suite must pass without skips')
    print('PASS checked Gateway integration:', runs[0], 'tests, no skips on', image)


if __name__ == '__main__':
    image, path = sys.argv[1:]
    verify(image, Path(path).read_text())
