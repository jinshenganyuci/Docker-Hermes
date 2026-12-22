"""Stage the locked 0.14 checks with compatibility.json in both file lists."""
from pathlib import Path
import shutil
import sys


# Only the packaging filter and the file inventory need adapting. Keep all
# assertions and compare every deployed file against the original payload.
RULES = {
    'scripts/prepare.sh': ("! -name plugin.yaml ! -name manifest.json -delete",
                           "! -name plugin.yaml ! -name manifest.json ! -name compatibility.json -delete"),
    'tests/builtin_check.py': ("path.name in {'plugin.yaml', 'manifest.json'}",
                               "path.name in {'plugin.yaml', 'manifest.json', 'compatibility.json'}"),
}


def stage(source, workspace):
    contract = source / 'plugin/wechat_native/compatibility.json'
    if not contract.is_file() or not contract.stat().st_size:
        raise ValueError('Missing signed WeChat compatibility contract')
    target = workspace / 'extensions/wechat-native'
    shutil.copytree(source, target)
    for name, (before, after) in RULES.items():
        path = target / name
        text = path.read_text()
        if text.count(before) != 1:
            raise ValueError(f'Review the WeChat file inventory in {name}')
        path.write_text(text.replace(before, after))
    shutil.copyfile(Path(__file__).resolve().parents[1] / 'compose.yaml', workspace / 'compose.yaml')


if __name__ == '__main__':
    source, workspace = map(Path, sys.argv[1:])
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import fetch_wechat_native as locked
    locked.verify_directory(source, locked.load_lock(locked.LOCK))
    stage(source, workspace)
