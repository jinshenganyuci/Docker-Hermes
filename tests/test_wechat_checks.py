from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import hashlib

from ci.wechat_checks import adapt, adapt_gateway_fixture, stage


class InventoryTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.src, self.output = root / 'source', root / 'checks'
        self.inventory = {
            'scripts/prepare.sh': "! -name manifest.json ! -name compatibility.json -delete",
            'tests/builtin_check.py': "path.name in {'plugin.yaml', 'manifest.json', 'compatibility.json'}",
        }
        for name, text in self.inventory.items():
            path = self.src / name
            path.parent.mkdir(parents=True)
            path.write_text(text)
        self.file = Path('plugin/wechat_native/compatibility.json')
        (self.src / self.file).parent.mkdir(parents=True)
        (self.src / self.file).write_text('{"epoch": 4}')

    def test_stages_contract_without_changing_locked_source(self):
        stage(self.src, self.output)
        staged = self.output / 'extensions/wechat-native'
        for name, text in self.inventory.items():
            self.assertEqual((self.src / name).read_text(), text)
            self.assertEqual((staged / name).read_text(), text)
        self.assertEqual((self.output / 'compose.yaml').read_bytes(),
                         (Path(__file__).resolve().parents[1] / 'compose.yaml').read_bytes())
        self.assertEqual((staged / self.file).read_bytes(), (self.src / self.file).read_bytes())

    def test_refuses_missing_contract(self):
        (self.src / self.file).unlink()
        with self.assertRaises(ValueError):
            stage(self.src, self.output)

    def test_refuses_empty_contract(self):
        (self.src / self.file).write_bytes(b'')
        with self.assertRaises(ValueError):
            stage(self.src, self.output)

    def test_unreviewed_gateway_fixture_is_not_rewritten(self):
        target = stage(self.src, self.output)
        path = target / 'tests/native_gateway_check.py'
        original = b'description="Schedule recurring or one-off agent tasks"'
        path.write_bytes(original)
        with self.assertRaisesRegex(ValueError, 'Gateway fixture'):
            adapt_gateway_fixture(target)
        self.assertEqual(path.read_bytes(), original)

    def test_host_stage_does_not_require_compose(self):
        target = stage(self.src, self.output, host_only=True)
        self.assertFalse((self.output / 'compose.yaml').exists())
        self.assertEqual((target / self.file).read_bytes(), (self.src / self.file).read_bytes())

    def test_rejects_adapter_drift_before_and_after_patch(self):
        target = stage(self.src, self.output)
        (target / 'compat').mkdir()
        recipe = target / 'compat/cron.py'
        recipe.write_bytes(b'changed')
        with patch('ci.wechat_checks.subprocess.run') as apply:
            with self.assertRaisesRegex(ValueError, 'cron.py'):
                adapt(target)
            apply.assert_not_called()
            approved = {'cron.py': (hashlib.sha256(b'changed').hexdigest(), '0' * 64)}
            with patch('ci.wechat_checks.ADAPTERS', approved):
                with self.assertRaisesRegex(ValueError, 'cron.py'):
                    adapt(target)
            apply.assert_called_once()
        self.assertEqual(recipe.read_bytes(), b'changed')
        self.assertEqual((target / self.file).read_bytes(), (self.src / self.file).read_bytes())
