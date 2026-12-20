"""Exercise the hand-off between the trusted controller, PR check and release."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from ci import bundle, dispatch, resolve

SHA = 'a' * 40
DESKTOP = 'docker.io/nousresearch/hermes-agent:v1.0.8-desktop@sha256:' + 'e' * 64
BRANCH = 'repair/v1.0.8-' + 'e' * 16
REF = {'object': {'sha': SHA}}
RUN = {'workflow_run_id': 123}
SUCCESS = dict(head_sha=SHA, head_branch=BRANCH, event='workflow_dispatch', run_attempt=1,
               status='completed', conclusion='success')


class HandoffTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.out = Path(folder.name) / 'output'
        environment = patch.dict(os.environ, dict(GITHUB_REF='refs/heads/main', TARGET_SHA=SHA,
                                 GITHUB_REPOSITORY='owner/repo', DESKTOP=DESKTOP, PR_BRANCH=BRANCH,
                                 GITHUB_OUTPUT=str(self.out), GITHUB_STEP_SUMMARY=str(self.out.parent/'summary')))
        environment.start()
        self.addCleanup(environment.stop)
        sleep = patch('ci.dispatch.time.sleep')
        sleep.start()
        self.addCleanup(sleep.stop)

    def test_explicit_dispatch_pins(self):
        with patch.object(dispatch, 'api', side_effect=[REF, RUN, dict(SUCCESS, status='queued'), SUCCESS]) as api:
            dispatch.dispatch('review')
            self.assertEqual(api.call_args_list[1].args, ('actions/workflows/review.yml/dispatches', {
                'ref': BRANCH, 'inputs': {'expected_sha': SHA, 'expected_desktop': DESKTOP}}))
            self.assertEqual(self.out.read_text(), 'run=123\n')
        with patch.object(dispatch, 'api', side_effect=[REF, RUN]) as api:
            dispatch.dispatch('release')
            self.assertEqual(api.call_args_list[1].args, ('actions/workflows/desktop.yml/dispatches', {
                'ref': 'main', 'inputs': {'mode': 'release', 'expected_sha': SHA, 'expected_desktop': DESKTOP}}))

    def test_no_fallback_on_error_or_wrong_review(self):
        for bad in (dict(head_sha='b'*40), dict(head_branch='other'), dict(event='push'), dict(run_attempt=2),
                    dict(status='waiting'), dict(conclusion='cancelled'), dict(conclusion='failure'),
                    dict(conclusion='skipped'), dict(conclusion=None)):
            with patch.object(dispatch, 'api', side_effect=[REF, RUN, dict(SUCCESS, **bad)]) as api:
                with self.assertRaises(ValueError):
                    dispatch.dispatch('review')
                self.assertEqual(api.call_count, 3)
                self.assertFalse(self.out.exists())
        for mode in ('release', 'review'):
            with patch.object(dispatch, 'api', return_value={'object': {'sha': 'b'*40}}) as api:
                with self.assertRaises(ValueError):
                    dispatch.dispatch(mode)
                api.assert_called_once()
            with patch.object(dispatch, 'api', side_effect=[REF, TimeoutError()]) as api:
                with self.assertRaises(TimeoutError):
                    dispatch.dispatch(mode)
                self.assertEqual(api.call_count, 2)

    def test_dispatch_pins_must_both_match_on_receipt(self):
        raw = json.dumps({'manifests': [dict(platform=dict(os='linux', architecture=a), digest='sha256:'+d*64)
                                       for a, d in [('amd64','a'), ('arm64','b')]]}).encode()
        pin = DESKTOP[:-64] + resolve.hashlib.sha256(raw).hexdigest()
        for sha, target in [(SHA, DESKTOP), ('b'*40, pin), ('', pin), (SHA, '')]:
            with patch.dict(os.environ, GITHUB_SHA=SHA, EXPECTED_SHA=sha, EXPECTED_DESKTOP=target), \
                    patch.object(resolve, 'call', side_effect=[b'{"tag_name":"v1.0.8"}', raw]):
                with self.assertRaises(SystemExit):
                    resolve.main()
                self.assertFalse(self.out.exists())

    def test_two_architectures_and_repair_state_must_agree(self):
        here = Path.cwd()
        os.chdir(self.out.parent)
        self.addCleanup(os.chdir, here)
        for name in ('image', 'candidate', 'comparison'):
            Path(name).mkdir()
            for field in bundle.FILES:
                Path(name, field).write_text(field)
        os.environ.update(REPAIR='false', MODE='release')
        digest = bundle.verify()
        Path('candidate/tiers.patch').write_text('one changed')
        with self.assertRaises(ValueError):
            bundle.verify()
        Path('comparison/tiers.patch').write_text('one changed')
        with self.assertRaises(ValueError):
            bundle.verify()
        os.environ['REPAIR'] = 'true'
        self.assertNotEqual(bundle.verify(), digest)
        Path('candidate/unexpected').touch()
        with self.assertRaises(ValueError):
            bundle.verify()
