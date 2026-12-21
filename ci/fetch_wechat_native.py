#!/usr/bin/env python3
"""Fetch only a locked WeChat Native plugin. No credentials, branches or fallback."""
import argparse
import hashlib
import io
import json
import re
import stat
import tarfile
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

REPO = 'jinshenganyuci/WeChat-Native'
EXT = 'extensions/wechat-native'
PROTOCOL = 'protocol/openapi.json'
LOCK = Path(__file__).resolve().parents[1] / 'wechat-native.lock.json'
MAX_ARCHIVE = 32 << 20
MAX_BYTES = 96 << 20
MAX_FILES = 4096


def require(ok, why):
    if not ok:
        raise ValueError(why)


def unique(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs), 'duplicate JSON keys')
    return result


def load_lock(path):
    doc = json.loads(path.read_bytes(), object_pairs_hook=unique)
    fields = {'schema', 'repository', 'commit', 'path', 'tree', 'plugin_version',
              'protocol_version', 'manifest_sha256'}
    require(type(doc) is dict and set(doc) == fields and type(doc['schema']) is int
            and doc['schema'] == 1, 'unexpected source lock format')
    require(doc['repository'] == REPO and doc['path'] == EXT, 'unexpected source')
    for name in ('commit', 'tree', 'manifest_sha256'):
        length = 64 if name == 'manifest_sha256' else 40
        require(re.fullmatch('[0-9a-f]{%d}' % length, doc[name]), 'invalid ' + name)
    for name in ('plugin_version', 'protocol_version'):
        require(re.fullmatch(r'[0-9]+\.[0-9]+\.[0-9]+(?:-[\w.-]+)?', doc[name]), name)
    return doc


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def download(commit):
    require(re.fullmatch('[0-9a-f]{40}', commit), 'supply a full lowercase commit SHA')
    url = f'https://codeload.github.com/{REPO}/tar.gz/{commit}'
    for attempt in range(3):
        try:
            with urllib.request.build_opener(NoRedirect).open(url, timeout=45) as response:
                return response.read(MAX_ARCHIVE + 1)
        except (urllib.error.URLError, TimeoutError):
            if attempt == 2:
                raise
            time.sleep(2 ** attempt)


def from_archive(data, commit):
    require(0 < len(data) <= MAX_ARCHIVE, 'invalid archive size')
    prefix = f'WeChat-Native-{commit}'
    entries, names = {}, set()
    protocol = None
    size = 0
    with tarfile.open(fileobj=io.BytesIO(data), mode='r:gz') as stream:
        for item in stream:
            parts = item.name.split('/')
            require(parts[0] == prefix and not {'', '.', '..'}.intersection(parts)
                    and '\\' not in item.name and len(parts) <= 40, 'invalid archive path')
            require(item.name not in names and len(names) < MAX_FILES, 'duplicate or excess files')
            names.add(item.name)
            if item.isdir():
                continue
            size += item.size
            require(item.type in (tarfile.REGTYPE, tarfile.AREGTYPE) and not item.sparse
                    and item.size >= 0 and size <= MAX_BYTES, 'unsupported archive entry')
            path = '/'.join(parts[1:])
            if not path.startswith(EXT + '/') and path != PROTOCOL:
                continue
            contents = stream.extractfile(item).read()
            require(len(contents) == item.size, 'short archive member')
            if path == PROTOCOL:
                protocol = json.loads(contents, object_pairs_hook=unique)['info']['version']
            else:
                entries[path[len(EXT)+1:]] = (bool(item.mode & 0o111), contents)
    require(protocol and entries, 'missing protocol or extension')
    return entries, protocol


def git_hash(kind, data):
    return hashlib.sha1(kind + b' ' + str(len(data)).encode() + b'\0' + data).digest()


def git_tree(directory):
    chunks = []
    def key(kv):
        return kv[0] + (b'/' if isinstance(kv[1], dict) else b'')
    for name, item in sorted(directory.items(), key=key):
        mode, oid = (b'40000', git_tree(item)) if isinstance(item, dict) else item
        chunks.append(mode + b' ' + name + b'\0' + oid)
    return git_hash(b'tree', b''.join(chunks))


def describe(commit, entries, protocol):
    root, manifest = {}, hashlib.sha256()
    for path, (executable, contents) in sorted(entries.items()):
        mode = b'100755' if executable else b'100644'
        manifest.update(mode + b'\0' + (EXT + '/' + path).encode() + b'\0' + hashlib.sha256(contents).digest())
        *parents, name = path.encode().split(b'/')
        node = root
        for parent in parents:
            node = node.setdefault(parent, {})
            require(type(node) is dict, 'file/directory collision')
        require(name not in node, 'file/directory collision')
        node[name] = mode, git_hash(b'blob', contents)
    plugin = 'plugin/wechat_native/'
    yaml = entries[plugin + 'plugin.yaml'][1].decode()
    ui = json.loads(entries[plugin + 'dashboard/manifest.json'][1], object_pairs_hook=unique)
    require(re.findall(r'^version: (\S+)$', yaml, re.M) == [ui['version']]
            and ui['name'] == 'wechat_native' and 'kind: platform\n' in yaml, 'plugin metadata mismatch')
    return dict(schema=1, repository=REPO, commit=commit, path=EXT, tree=git_tree(root).hex(),
                plugin_version=ui['version'], protocol_version=protocol, manifest_sha256=manifest.hexdigest())


def verify_directory(path, lock):
    require(path.is_dir() and not path.is_symlink(), 'expected a local directory')
    entries = {}
    for p in path.rglob('*'):
        mode = p.lstat().st_mode
        if stat.S_ISDIR(mode):
            continue
        require(stat.S_ISREG(mode) and p.stat().st_nlink == 1, 'non-regular or linked file')
        entries[p.relative_to(path).as_posix()] = (bool(mode & 0o111), p.read_bytes())
    require(describe(lock['commit'], entries, lock['protocol_version']) == lock, 'staged source differs from lock')


def install(path, entries, lock):
    if path.exists() or path.is_symlink():
        verify_directory(path, lock)  # Never overwrite untracked changes.
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        stage = Path(tmp) / 'source'
        for rel, (executable, data) in entries.items():
            file = stage / rel
            file.parent.mkdir(parents=True, exist_ok=True)
            with file.open('xb') as stream:
                stream.write(data)
            file.chmod(0o755 if executable else 0o644)
        # Read-only bind mounts must also work under the unprivileged Hermes UID.
        for folder in [stage, *(p for p in stage.rglob('*') if p.is_dir())]:
            folder.chmod(0o755)
        verify_directory(stage, lock)
        stage.rename(path)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--lock', type=Path, default=LOCK)
    p.add_argument('--archive', type=Path, help='offline Git archive, subject to the same checks')
    action = p.add_mutually_exclusive_group(required=True)
    action.add_argument('--output', type=Path, help='install to a clean directory')
    action.add_argument('--verify', type=Path, help='verify an existing tree without network')
    action.add_argument('--update', metavar='FULL_SHA', help='explicit lock regeneration, review the diff')
    args = p.parse_args()
    if args.update is not None:
        commit = args.update
        require(re.fullmatch('[0-9a-f]{40}', commit), 'full lowercase commit SHA required')
    else:
        lock = load_lock(args.lock)
        commit = lock['commit']
    if args.verify:
        require(not args.archive, 'verify accepts a directory only')
        verify_directory(args.verify, lock)
    else:
        if args.archive:
            with args.archive.open('rb') as file:
                data = file.read(MAX_ARCHIVE + 1)
        else:
            data = download(commit)
        entries, protocol = from_archive(data, commit)
        current = describe(commit, entries, protocol)
        if args.update is not None:
            with tempfile.TemporaryDirectory(dir=args.lock.parent) as tmp:
                new = Path(tmp) / 'lock.json'
                new.write_text(json.dumps(current, indent=2) + '\n')
                lock = load_lock(new)
                new.replace(args.lock)
        else:
            require(lock == current, 'archive differs from lock')
            install(args.output, entries, lock)
    print('WeChat Native', commit, 'tree', lock['tree'], 'sha256', lock['manifest_sha256'])


if __name__ == '__main__':
    main()
