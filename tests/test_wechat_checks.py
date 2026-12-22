from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from ci.wechat_checks import RULES, stage


class InventoryTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.src, self.output = root / 'source', root / 'checks'
        for name, (before, _) in RULES.items():
            path = self.src / name
            path.parent.mkdir(parents=True)
            path.write_text(before)
        self.file = Path('plugin/wechat_native/compatibility.json')
        (self.src / self.file).parent.mkdir(parents=True)
        (self.src / self.file).write_text('{"epoch": 2}')

    def test_stages_contract_without_changing_locked_source(self):
        stage(self.src, self.output)
        staged = self.output / 'extensions/wechat-native'
        for name, (before, after) in RULES.items():
            self.assertEqual((self.src / name).read_text(), before)
            self.assertEqual((staged / name).read_text(), after)
            self.assertIn('compatibility.json', after)
        self.assertEqual((staged / self.file).read_bytes(), (self.src / self.file).read_bytes())

    def test_refuses_missing_contract(self):
        (self.src / self.file).unlink()
        with self.assertRaises(ValueError):
            stage(self.src, self.output)

    def test_refuses_drift_or_ambiguous_file_lists(self):
        for index, (name, (before, _)) in enumerate(RULES.items()):
            for count in (0, 2):
                (self.src / name).write_text(before * count)
                with self.subTest(name=name, count=count), self.assertRaises(ValueError):
                    stage(self.src, self.output / f'case-{index}-{count}')
            (self.src / name).write_text(before)
