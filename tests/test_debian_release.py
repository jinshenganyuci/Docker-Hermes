"""The Debian handoff may narrow the platform, never the upstream or review checks."""
from contextlib import redirect_stdout
import hashlib
from io import StringIO
import json
import os
from pathlib import Path
import unittest
from unittest.mock import patch

from ci import resolve


class DebianReleaseTests(unittest.TestCase):
    digest = 'sha256:' + 'a' * 64

    def test_marker_is_bound_to_the_freshly_resolved_digest(self):
        for event in ('push', 'workflow_dispatch', 'schedule'):
            self.assertTrue(resolve.debian_release(self.digest, self.digest, event))
            self.assertFalse(resolve.debian_release('', self.digest, event))
            for marker in ('latest', self.digest[:-1], self.digest + '\n' + self.digest):
                with self.assertRaises(ValueError):
                    resolve.debian_release(marker, self.digest, event)
        changed = 'sha256:' + 'b' * 64
        for event in ('push', 'workflow_dispatch'):
            with self.assertRaises(SystemExit):
                resolve.debian_release(self.digest, changed, event)
        self.assertFalse(resolve.debian_release(self.digest, changed, 'schedule'))

    def test_single_manifest_must_be_explicit_and_match_the_platform(self):
        single = b'{"layers":[{}]}'
        entries = resolve.published_entries(single, True)
        self.assertEqual(entries, {'amd64': 'sha256:' + hashlib.sha256(single).hexdigest()})
        with self.assertRaises((KeyError, ValueError)):
            resolve.published_entries(single, False)
        for invalid in (b'{}', b'{"manifests":[]}', b'{"layers":[{}],"manifests":[]}'):
            with self.assertRaises(ValueError):
                resolve.published_entries(invalid, True)
        with patch.object(resolve, 'call', return_value=b'{"os":"linux","architecture":"wrong"}'):
            with self.assertRaisesRegex(ValueError, 'Platform mismatch'):
                resolve.verify_images('repo', entries, 'version', 'rev', self.digest)

    def test_scheduled_handoff_checks_the_commit_and_both_tags(self):
        upstream = json.dumps({'manifests': [
            {'platform': {'os': 'linux', 'architecture': arch}, 'digest': 'sha256:' + digit * 64}
            for arch, digit in [('amd64', 'a'), ('arm64', 'b')]]}).encode()
        base = 'sha256:' + hashlib.sha256(upstream).hexdigest()
        env = dict(GITHUB_SHA='c' * 40, GITHUB_REPOSITORY='owner/example',
                   GITHUB_EVENT_NAME='schedule', DEBIAN_AMD64=base)
        labels = {'org.opencontainers.image.revision': env['GITHUB_SHA'],
                  'org.opencontainers.image.version': 'v99.2.9-full-r3',
                  'org.opencontainers.image.base.digest': base,
                  'local.hermes.tiers': 'all-v3', 'local.hermes.wechat-native': 'builtin-v1'}
        def check(version_match=True, **changes):
            cfg = {'os': 'linux', 'architecture': 'amd64', 'config': {'Labels': {**labels, **changes}}}
            manifest = b'{"layers":[{}]}'
            replies = [b'{"tag_name":"v99.2.9"}', upstream, manifest,
                       manifest if version_match else b'{}']
            if version_match:
                replies.append(json.dumps(cfg).encode())
            replies.append(b'[]')  # No repair PR is pending.
            output = StringIO()
            with patch.dict(os.environ, env, clear=True), redirect_stdout(output), \
                    patch.object(resolve, 'call', side_effect=replies):
                resolve.main()
            data = dict(line.split('=', 1) for line in output.getvalue().splitlines())
            self.assertEqual(data['debian_amd64'], 'true')
            self.assertEqual(data['comparison'], 'amd64-recheck')
            return data['build']
        self.assertEqual(check(), 'false')
        self.assertEqual(check(False), 'true')
        for key in labels:
            self.assertEqual(check(**{key: 'stale'}), 'true')

    def test_handoff_archives_only_primary_build_and_keeps_registry_upload_external(self):
        workflow = (Path(__file__).resolve().parents[1] / '.github/workflows/desktop.yml').read_text()
        self.assertIn('trailers:key=Debian-AMD64,valueonly', workflow)
        self.assertIn("debian_amd64 == 'true' && 'amd64'", workflow)
        self.assertIn("debian_amd64 == 'true' && 'ubuntu-24.04'", workflow)
        freeze = workflow.split('      - name: Freeze the tested image\n')[1].split('\n  verify:')[0]
        self.assertEqual(freeze.count("if: matrix.variant != 'amd64-recheck' && needs.probe.outputs.repair == 'false' && (inputs.mode || 'release') == 'release'"), 2)
        self.assertIn('name: tested-${{ matrix.arch }}', freeze)
        self.assertIn('sha256sum image.tar.gz > SHA256SUMS', freeze)
        for gate in ('stage', 'publish'):
            config = workflow.split('\n  ' + gate + ':\n')[1].split('\n    runs-on:')[0]
            self.assertIn("needs.resolve.outputs.debian_amd64 == 'false'", config)
            self.assertIn('needs.audit.outputs.approved == needs.verify.outputs.digest', config)
        audit = workflow.split('\n  audit:\n')[1].split('\n  merge:\n')[0]
        self.assertIn('python3 -I -B ci/audit.py', audit)
        self.assertIn('test "$APPROVED" = "$EXPECTED"', audit)
        self.assertEqual(workflow.count('name: candidate-${{ needs.resolve.outputs.comparison }}'), 2)
