#!/usr/bin/env python3
"""Install WeChat Native management and source badges."""
import hashlib
import os
from pathlib import Path
import sys
import tempfile

EXPECTED = {
    "index.tsx": "cc95b04e718e0b387dbb27217a7cbca549328fe7828ff50c27fefe9e2bbbd32e",
    "sheets.tsx": "d9c0696103b4e4078c1410bc0330bc75b41c4c09ae92bcba75f14969ca63cb39",
}
COMPONENT = "WechatNative.tsx"
IMPORT = "import WechatNative from './WechatNative'"
NATIVE_GUARD = "platform.id !== 'wechat_native' && "
MARKER = "<PlatformHint platform={platform} />"
PANEL = "{platform.id === 'wechat_native' && <WechatNative />}"

# PlatformAvatar uses the brand color on platform cards. PlatformSourceGlyph
# inherits the sidebar's grey, so opt in to color only for the native adapter.
WEIXIN = "  weixin: { Icon: SiWechat, color: '#07C160', kind: 'brand' },"
GLYPH = '<Icon aria-hidden="true" className="portal-session-source-svg" title="" />'
VIEWS = {
    "app/messaging/platform-icon.tsx": (
        "d59122f267465051019e37a697d993d08647b59b5a5ce9b5ff91a9a6b0fbb3ab",
        (
            (WEIXIN, WEIXIN + "\n" + WEIXIN.replace("weixin:", "wechat_native:")),
            (GLYPH, """<Icon
            aria-hidden="true"
            className="portal-session-source-svg"
            style={platformId === 'wechat_native' ? { color: spec.color } : undefined}
            title=""
          />"""),
        ),
    ),
    "lib/session-source.ts": (
        "3bd0a0d4e24b0aa05f54acd48abb27c18e609b14650c6137dbf863a2493dae99",
        (("  weixin: 'WeChat',", "  wechat_native: 'WeChat Native',\n  weixin: 'WeChat',"),),
    ),
}


def update_view(name: str, original: bytes) -> bytes:
    digest, edits = VIEWS[name]
    text = clean = original.decode()
    for before, after in edits:
        clean = clean.replace(after, before, 1)
    if hashlib.sha256(clean.encode()).hexdigest() != digest:
        raise SystemExit(f"Unsupported Hermes source in {name}. Check the view before installing.")
    modified = clean
    for before, after in edits:
        if modified.count(before) != 1:
            raise SystemExit(f"Missing or ambiguous platform marker in {name}")
        modified = modified.replace(before, after, 1)
    if text not in (modified, clean):
        raise SystemExit(f"Partial installation in {name}")
    return modified.encode()


def patch(name: str, original: bytes) -> bytes:
    text = original.decode("utf-8")
    clean = text.replace(IMPORT + "\n", "", 1)
    lines = clean.splitlines(keepends=True)
    clean = "".join(line for line in lines if line.strip() != PANEL)
    clean = clean.replace(NATIVE_GUARD, "")
    if hashlib.sha256(clean.encode()).hexdigest() != EXPECTED[name]:
        raise SystemExit(f"Unsupported Hermes source in {name}. Check the messaging views before installing.")
    if clean.count(MARKER) != 1 or clean.count("import './messaging.css'") != 1:
        raise SystemExit(f"Missing or ambiguous mount point in {name}")
    indent = clean[:clean.index(MARKER)].split("\n")[-1]
    modified = clean.replace("import './messaging.css'", "import './messaging.css'\n" + IMPORT)
    if name == "sheets.tsx":
        # Leave the fixed sheet heading small. Even 500 grants must scroll.
        modified = modified.replace('            {!viaRelay ? (\n              <SheetSetupSections',
                                     '            ' + PANEL + '\n            {' + NATIVE_GUARD +
                                     '!viaRelay ? (\n              <SheetSetupSections')
        modified = modified.replace('{!viaRelay && !telegramReady ?', '{' + NATIVE_GUARD + '!viaRelay && !telegramReady ?')
    else:
        modified = modified.replace(MARKER, MARKER + "\n" + indent + PANEL)
        modified = modified.replace('{!platform.relay_exclusive && (\n        <DirectSetupSections',
                                   '{' + NATIVE_GUARD + '!platform.relay_exclusive && (\n        <DirectSetupSections')
    if modified.count(PANEL) != 1 or NATIVE_GUARD not in modified:
        raise SystemExit("Unrecognized setup section")
    if text not in (modified, clean):
        raise SystemExit(f"Partial or ambiguous previous installation in {name}")
    return modified.encode()


def install(desktop: Path) -> None:
    root = desktop.resolve(strict=True) / "src"
    views = root / "app/messaging"
    assets = {views / COMPONENT: COMPONENT}
    targets = [views / name for name in EXPECTED] + [root / name for name in VIEWS] + list(assets)
    if any(dest.is_symlink() or dest.parent.resolve(strict=True) != dest.parent for dest in targets):
        raise SystemExit("Refusing to write through symlinks")
    # Validate the entire patch set before writing any file.
    changes = {views / name: patch(name, (views / name).read_bytes()) for name in EXPECTED}
    changes.update({root / name: update_view(name, (root / name).read_bytes()) for name in VIEWS})
    for dest, name in assets.items():
        source = Path(__file__).with_name(name).read_bytes()
        if dest.exists() and dest.read_bytes() != source:
            raise SystemExit(f"Conflicting {name}. Start from a fresh image source tree.")
        changes[dest] = source
    for dest, data in changes.items():
        if dest.exists() and dest.read_bytes() == data:
            continue
        with tempfile.NamedTemporaryFile(dir=dest.parent, delete=False) as handle:
            handle.write(data)
            os.fchmod(handle.fileno(), 0o644)
        os.replace(handle.name, dest)
    print("WeChat Native management and platform badges ready.")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Usage: apply.py <apps/desktop>")
    install(Path(sys.argv[1]))
