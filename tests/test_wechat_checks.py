from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from ci.wechat_checks import stage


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
        (self.src / self.file).write_text('{"epoch": 5}')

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

    def test_keeps_locked_recipes_and_gateway_fixture_byte_exact(self):
        files = ('compat/cron.py', 'compat/webapp.py', 'tests/native_gateway_check.py')
        for name in files:
            source = self.src / name
            source.parent.mkdir(exist_ok=True)
            source.write_bytes(name.encode())
        target = stage(self.src, self.output)
        for name in files:
            self.assertEqual((target / name).read_bytes(), name.encode())

    def test_does_not_overlay_an_existing_extension(self):
        stage(self.src, self.output)
        with self.assertRaises(FileExistsError):
            stage(self.src, self.output)
