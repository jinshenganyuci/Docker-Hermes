"""Stage the verified WeChat source unchanged for the Compose and Gateway checks."""
from pathlib import Path
import shutil
import sys


def stage(source, workspace):
    contract = source / 'plugin/wechat_native/compatibility.json'
    if not contract.is_file() or not contract.stat().st_size:
        raise ValueError('Missing signed WeChat compatibility contract')
    target = workspace / 'extensions/wechat-native'
    shutil.copytree(source, target)
    shutil.copyfile(Path(__file__).resolve().parents[1] / 'compose.yaml', workspace / 'compose.yaml')


if __name__ == '__main__':
    source, workspace = map(Path, sys.argv[1:])
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import fetch_wechat_native as locked
    locked.verify_directory(source, locked.load_lock(locked.LOCK))
    stage(source, workspace)
