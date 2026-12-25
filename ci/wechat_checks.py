"""Stage the locked plugin and a separate, reviewed Desktop build adapter."""
import argparse
import hashlib
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

# Only these two build recipes change for Hermes 1.1.1. Keep the signed
# plugin, UI and original source tree byte-for-byte intact.
ADAPTERS = {
    'cron.py': (
        '07e6bd38573c5c97d057bcfd8ec96ce74f920a444fda05d8d405e90c73ee7263',
        'f44485597cd4ebbb81cf330612a110b0512fe8728dcd719858373400320b7755',
    ),
    'webapp.py': (
        '8c4c676cdc6a70750af441072c29c12622e8f3772717aa103a972007aec7f7ba',
        'e0dc8c484ed6a12311d3ec18ccdc286140833fd34541b7a3f42692a49f764cab',
    ),
}


def check_adapters(folder, index):
    for name, hashes in ADAPTERS.items():
        path = folder / name
        if path.is_symlink() or hashlib.sha256(path.read_bytes()).hexdigest() != hashes[index]:
            raise ValueError(f'Unexpected WeChat build adapter: {name}')


def adapt(target):
    """Apply only the reviewed host diff in a scratch directory with no plugin files."""
    patch = Path(__file__).resolve().with_name('wechat-host.patch')
    folder = target / 'compat'
    check_adapters(folder, 0)
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        for name in ADAPTERS:
            shutil.copyfile(folder / name, work / name)
        subprocess.run(['git', 'apply', '--no-index', '-p2', '--whitespace=error', str(patch)],
                       cwd=work, check=True)
        if {p.name for p in work.iterdir()} != set(ADAPTERS):
            raise ValueError('Unexpected file in WeChat adapter patch')
        check_adapters(work, 1)
        for name in ADAPTERS:
            shutil.copyfile(work / name, folder / name)
    check_adapters(folder, 1)


def adapt_gateway_fixture(target):
    """Exercise 1.1 scheduling and consent on disposable, simulated clients only."""
    path = target / 'tests/native_gateway_check.py'
    patch = Path(__file__).resolve().with_name('wechat-gateway.patch')
    if path.is_symlink() or hashlib.sha256(path.read_bytes()).hexdigest() != '7880c6050fd697fe5da36970dd0de29df0693fc60a32ce0bdce6fc08b4e9abfe':
        raise ValueError('Unexpected Gateway fixture')
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        staged = work / path.name
        shutil.copyfile(path, staged)
        subprocess.run(['git', 'apply', '--no-index', '-p2', '--whitespace=error', str(patch)],
                       cwd=work, check=True)
        if (set(work.iterdir()) != {staged} or staged.is_symlink()
                or hashlib.sha256(staged.read_bytes()).hexdigest() != '23b12cb0090bbc96e1f213db5ebdaa94715223062fa908a02e27762f55a07c98'):
            raise ValueError('Unexpected adapted Gateway fixture')
        shutil.copyfile(staged, path)


def stage(source, workspace, *, host_only=False):
    contract = source / 'plugin/wechat_native/compatibility.json'
    if not contract.is_file() or not contract.stat().st_size:
        raise ValueError('Missing signed WeChat compatibility contract')
    target = workspace / 'extensions/wechat-native'
    shutil.copytree(source, target)
    if not host_only:
        shutil.copyfile(Path(__file__).resolve().parents[1] / 'compose.yaml', workspace / 'compose.yaml')
    return target


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('source', type=Path)
    parser.add_argument('workspace', type=Path)
    parser.add_argument('--host-only', action='store_true')
    args = parser.parse_args()
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import fetch_wechat_native as locked
    locked.verify_directory(args.source, locked.load_lock(locked.LOCK))
    staged = stage(args.source, args.workspace, host_only=args.host_only)
    adapt(staged)
    if not args.host_only:
        adapt_gateway_fixture(staged)
