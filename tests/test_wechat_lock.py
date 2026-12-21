import importlib.util
import io
import json
import tarfile
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

spec = importlib.util.spec_from_file_location('fetch_wechat_native', Path(__file__).resolve().parents[1] / 'ci/fetch_wechat_native.py')
f = importlib.util.module_from_spec(spec)
spec.loader.exec_module(f)

SHA = '7' * 40
FILES = {
    'plugin/wechat_native/plugin.yaml': (False, b'kind: platform\nversion: 1.2.3\n'),
    'plugin/wechat_native/dashboard/manifest.json': (False, b'{"version":"1.2.3","name":"wechat_native"}'),
    'scripts/check.sh': (True, b'exit 0\n'),
}


def make_archive(extra=()):
    entries = [(f.EXT + '/' + path, mode, data, tarfile.REGTYPE) for path, (mode, data) in FILES.items()]
    entries.append((f.PROTOCOL, False, b'{"info":{"version":"1.0.0-draft.9"}}', tarfile.REGTYPE))
    contents = io.BytesIO()
    with tarfile.open(mode='w:gz', fileobj=contents) as tar:
        for name, executable, data, kind in entries + list(extra):
            entry = tarfile.TarInfo('WeChat-Native-' + SHA + '/' + name)
            entry.type = kind
            entry.mode = 0o755 if executable else 0o644
            entry.size = len(data)
            tar.addfile(entry, io.BytesIO(data))
    return contents.getvalue()


class TestWeChatLock(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.lock = f.describe(SHA, FILES, '1.0.0-draft.9')
        self.out = self.root / 'output'

    def test_checked_in_lock_and_strict_fields(self):
        lock = f.load_lock(f.LOCK)
        path = self.root / 'bad.json'
        for key, value in [('commit','main'), ('path','other'), ('schema',True), ('tree','7'),
                           ('other',0), ('manifest_sha256','f'), ('repository','another/fork')]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                path.write_text(json.dumps({**lock, key:value}))
                f.load_lock(path)
        path.write_text('{"commit":"bad",' + json.dumps(lock)[1:])
        with self.assertRaises(ValueError):
            f.load_lock(path)

    def test_rejects_wrong_source_and_unsafe_or_duplicate_members(self):
        with self.assertRaises(ValueError):
            f.from_archive(make_archive(), '8' * 40)
        for path, kind in [(f.EXT + '/../x', b'0'), (f.EXT + '//x', b'0'), ('../x', b'0'),
                           (f.EXT + '/symlink', b'2'), (f.EXT + '/hardlink', b'1'),
                           (f.EXT + '/scripts/check.sh', b'0'), ('protocol/openapi.json', b'0')]:
            with self.subTest(path=path), self.assertRaises(ValueError):
                f.from_archive(make_archive([(path, False, b'', kind)]), SHA)

    def test_install_and_reverify_without_overwriting(self):
        entries, protocol = f.from_archive(make_archive(), SHA)
        self.assertEqual(entries, FILES)
        self.assertEqual(f.describe(SHA, entries, protocol), self.lock)
        f.install(self.out, entries, self.lock)
        f.install(self.out, entries, self.lock)
        target = self.out / 'scripts/check.sh'
        target.chmod(0o644)
        with self.assertRaises(ValueError):
            f.verify_directory(self.out, self.lock)
        target.chmod(0o755)
        target.write_text('changed')
        with self.assertRaises(ValueError):
            f.install(self.out, entries, self.lock)
        self.assertEqual(target.read_text(), 'changed')
        target.unlink()
        target.symlink_to(self.root)
        with self.assertRaises(ValueError):
            f.verify_directory(self.out, self.lock)

    def test_failed_verification_leaves_no_partial_source(self):
        for key in ('tree', 'manifest_sha256', 'plugin_version'):
            with self.subTest(key=key), self.assertRaises(ValueError):
                f.install(self.out, FILES, {**self.lock, key:'bad'})
            self.assertFalse(self.out.exists())

    def test_normal_fetch_only_reads_the_explicit_lock(self):
        lock = self.root / 'pinned.json'
        original = json.dumps(self.lock).encode()
        lock.write_bytes(original)
        argv = ['fetch', '--lock', str(lock), '--output', str(self.out)]
        with patch('sys.argv', argv), patch.object(f, 'download', return_value=make_archive()) as download:
            f.main()
        download.assert_called_once_with(SHA)
        self.assertEqual(lock.read_bytes(), original)
        f.verify_directory(self.out, self.lock)

    def test_workflows_never_track_the_wechat_branch_or_rewrite_the_lock(self):
        root = f.LOCK.parent
        workflows = list((root / '.github/workflows').glob('*.yml'))
        self.assertTrue(workflows)
        for path in [*workflows, root / 'ci/wechat-source.sh', root / 'Dockerfile']:
            with self.subTest(path=path.name):
                text = path.read_text()
                self.assertNotIn('--update', text)
                self.assertNotIn('jinshenganyuci/WeChat-Native', text)
                self.assertNotIn('repository_dispatch:', text)
        self.assertIn('releases/latest', (root / 'ci/resolve.py').read_text())

    def test_metadata_must_agree(self):
        changed = {**FILES, 'plugin/wechat_native/plugin.yaml':(False, b'kind: platform\nversion: 9.9.9\n')}
        with self.assertRaises(ValueError):
            f.describe(SHA, changed, '1.0.0')
