"""Prepare an unmodified, verified extension and the stock Compose file for checks."""
import argparse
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
    return target


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('source', type=Path)
    parser.add_argument('workspace', type=Path)
    args = parser.parse_args()
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import fetch_wechat_native as locked
    locked.verify_directory(args.source, locked.load_lock(locked.LOCK))
    stage(args.source, args.workspace)
