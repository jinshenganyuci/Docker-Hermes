"""Check the signed release and hosted updater without network or a paired phone."""
import json
import os
from pathlib import Path
import socket
import sys
import tempfile
from unittest.mock import patch


def main():
    mode, = sys.argv[1:]
    assert __debug__ and mode in ('external', 'builtin')
    assert os.geteuid() == 10000 and {name for _, name in socket.if_nameindex()} == {'lo'}
    host = Path('/opt/hermes')
    builtin = mode == 'builtin'
    extension = Path('/extension' if builtin else '/locked')
    plugins = host / 'plugins' if builtin else extension / 'plugin'
    lock = json.loads(((host if builtin else Path('/')) / 'wechat-native.lock.json').read_bytes())
    sys.path[:0] = [str(plugins), str(host)]
    from wechat_native.updates import control, loader, package

    # Reconstruct the signed contract from the original tree, before the image
    # changes plugin.yaml to standalone or omits build-only metadata.
    for module in (control, loader, package):
        assert Path(module.__file__).resolve().parent == plugins / 'wechat_native/updates'
    files = {p.relative_to(extension).as_posix(): p.read_bytes()
             for folder in ('plugin', 'compat', 'runtime', 'ui')
             for p in (extension / folder).rglob('*') if p.is_file()}
    manifest = files[package.INDEX]
    signed = package.verify(manifest)
    described, sources = package.describe(files)
    assert signed == described == control._base()
    assert signed['version'] == lock['plugin_version'] and package.REPO == lock['repository']
    compatibility = files[package.PLUGIN + 'compatibility.json']
    assert (plugins / 'wechat_native/compatibility.json').read_bytes() == compatibility
    assert json.loads(compatibility)['epoch'] == 5, 'Unexpected WeChat Native host compatibility epoch'
    assert lock['protocol_version'] == '1.0.0-draft.14', 'Unexpected WeChat Native protocol revision'
    assert files['ui/WechatGroups.tsx'].strip(), 'Missing signed group administration UI'
    assert {'hermes/group_settings.py', 'hermes/group_resources.py', 'hermes/group_exports.py',
            'hermes/restricted.py', 'hermes/steering.py'} <= sources.keys(), 'Missing signed group runtime'

    # Feed the real check route's backend only the pinned revision and its
    # signed index. No contact with the upstream branch or a running Gateway.
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp)
        view = control.operation(home, 'status')
        assert view['builtin'] == view['current'] == signed['version']
        with patch.object(package, '_get', side_effect=[lock['commit'].encode(), manifest]):
            assert control.operation(home, 'check')['state'] == 'current'
        invalid = dict(json.loads(manifest), payload='0' * 64)
        with patch.object(package, '_get', side_effect=[lock['commit'].encode(), package.canonical(invalid)]):
            try:
                control.operation(home, 'check')
            except package.UpdateError:
                pass
            else:
                raise AssertionError('Accepted altered update metadata')
        assert control.operation(home, 'status') == view and not any(home.iterdir())
    print('PASS signed WeChat Native update contract, status and tamper rejection', mode, signed['version'])

    # Only the complete image installs the Cron binding required by the loader.
    if builtin:
        loader.preflight(sources)
        print('PASS signed WeChat Native preflight against installed host', signed['version'])


if __name__ == '__main__':
    main()
