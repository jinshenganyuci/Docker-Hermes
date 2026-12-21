"""Immutable attachment snapshots for one authenticated, routed final reply."""
from __future__ import annotations

import asyncio
from contextlib import suppress
import hashlib
import os
from pathlib import Path
import re
import secrets
import stat
import time
from urllib.parse import urlsplit

from .phone import PhoneError
from .private_file import prepare_private_file
from .transport_media import _PROBE, _mime, _name, _size

_MAX_PARTS = 10
_ATTEMPT = re.compile("[a-f0-9]{32}")
_CACHE = ("cache/images", "cache/documents", "cache/screenshots", "cache/audio",
          "cache/videos", "image_cache", "document_cache", "audio_cache", "video_cache", "workspace")


class Unsendable(Exception):
    """Only fixed, user-safe reasons. Never include an exception, path or URL."""


def attachment_hint(exc, *, video=False):
    if isinstance(exc, Unsendable) and exc.args:
        reason = exc.args[0]
    elif isinstance(exc, FileNotFoundError):
        reason = "文件已不存在，请重新生成后发送。"
    elif isinstance(exc, PermissionError):
        reason = "无法读取附件或写入私有缓存，请检查文件权限。"
    elif isinstance(exc, PhoneError) and exc.code == "media_too_large":
        reason = "文件超出大小限制。图片和普通文件上限 32 MiB，视频上限 128 MiB。"
    elif video:
        return "视频未发送。请使用 H.264 编码的 MP4 文件。"
    elif isinstance(exc, PhoneError) and exc.code == "invalid_media":
        reason = "文件为空或文件名不受支持。"
    else:
        reason = "无法完成附件预处理，请稍后重试。"
    return "附件未发送。" + reason


def _roots(home: Path, owner: bool):
    roots = tuple(home / item for item in _CACHE)
    return roots + (Path("/workspace"),) if owner else roots


def _open_source(path: Path, home: Path, owner: bool):
    """Do not let a shared process's /tmp or the other profile caches become a file tool."""
    for root in _roots(home, owner):
        if path.is_relative_to(root):
            break
    else:
        # The video converter returns MEDIA:<home>/cache/scratch/x-gif.<id>/<file>.gif.
        # Do not grant access to arbitrary scratch data, even to other files in that job.
        root = home / "cache/scratch"
        if (not owner or path.parent.parent != root or path.suffix.lower() != ".gif"
                or not re.fullmatch(r"x-gif\.[A-Za-z0-9_-]{6,32}", path.parent.name)):
            raise Unsendable("文件不在允许发送的目录内，请使用当前智能体的工作区或媒体缓存。")
    relative = path.relative_to(root)
    if (not path.is_absolute() or not relative.parts or any(p.startswith(".") for p in relative.parts)
            or path.resolve(strict=True) != path):
        raise Unsendable("仅支持允许目录中的普通文件，不能使用隐藏路径或符号链接。")
    # Pin every component during traversal. A rename to a symlink between
    # Hermes' path validation and the copy must not open a different tree.
    dfd = os.open("/", os.O_DIRECTORY | os.O_RDONLY)
    try:
        for part in path.parent.parts[1:]:
            child = os.open(part, os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY, dir_fd=dfd)
            os.close(dfd)
            dfd = child
        fd = os.open(path.name, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW, dir_fd=dfd)
    finally:
        os.close(dfd)
    return os.fdopen(fd, "rb")


def _type(path: Path, head: bytes, document: bool, image: bool):
    suffix = path.suffix.lower()
    if not document and not image and suffix == ".mp4":
        _mime("video", head)
        return "video"
    if head.startswith((b"GIF87a", b"GIF89a")) or suffix == ".gif":
        if not head.startswith((b"GIF87a", b"GIF89a")):
            raise Unsendable("文件格式与 GIF 不符。")
        return "native_gif"
    if not document and (image or suffix in (".jpg", ".jpeg", ".png")):
        if not head.startswith((b"\xff\xd8\xff", b"\x89PNG\r\n\x1a\n")):
            raise Unsendable("图片格式不符，请使用 JPEG 或 PNG。")
        return "image"
    return "file"


def _check_snapshot(path, kind):
    if kind in ("file", "video"):
        return
    from PIL import Image

    try:
        with Image.open(path, formats=["GIF"] if kind == "native_gif" else ["JPEG", "PNG"]) as pic:
            if kind == "native_gif":
                if max(pic.size) > 1024:
                    raise Unsendable("GIF 宽或高超过 1024 像素，请缩小尺寸。")
                if not pic.is_animated:
                    raise Unsendable("这是单帧 GIF，请使用多帧动图。")
                pixels = duration = 0
                for i in range(241):
                    try:
                        pic.seek(i)
                    except EOFError:
                        break
                    if i == 240:
                        raise Unsendable("GIF 超过 240 帧，请降低帧率或缩短片段。")
                    pixels += pic.width * pic.height
                    duration += pic.info.get("duration", 0)
                    if pixels > 16_000_000:
                        raise Unsendable("GIF 解码总像素超过 1600 万，请缩小尺寸或降低帧率。")
                    if duration > 60000:
                        raise Unsendable("GIF 单次播放超过 60 秒，请缩短片段。")
                    pic.load()
            else:
                if pic.width * pic.height > 12_000_000:
                    raise Unsendable("图片超过 1200 万像素，请缩小尺寸。")
                pic.verify()
    except (Image.DecompressionBombError, SyntaxError, EOFError, OSError, ValueError) as exc:
        raise Unsendable("GIF 格式错误或数据损坏。" if kind == "native_gif" else "图片格式错误或数据损坏。") from exc


def _copy(source, target, info):
    digest = hashlib.sha256()
    with os.fdopen(os.open(target, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "wb") as dest:
        prepare_private_file(dest.fileno())
        while block := source.read(1 << 18):
            if dest.tell() + len(block) > info.st_size:
                raise Unsendable("复制期间文件发生变化，请等待生成完成后重试。")
            dest.write(block)
            digest.update(block)
        if dest.tell() != info.st_size or os.fstat(source.fileno()).st_ctime_ns != info.st_ctime_ns:
            raise Unsendable("复制期间文件发生变化，请等待生成完成后重试。")
        dest.flush()
        os.fsync(dest.fileno())
    return digest.hexdigest()


class Spool:
    def __init__(self, root):
        self.root = Path(root) / "outgoing"

    def discard(self, path):
        if (path.parent.parent != self.root or not _ATTEMPT.fullmatch(path.parent.name)
                or path.parent.resolve() != path.parent):
            raise Unsendable
        path.unlink(missing_ok=True)
        with suppress(FileNotFoundError):
            path.parent.rmdir()

    def sweep(self):
        # Only orphaned pre-commit copies can outlive the one-hour reply window.
        if not self.root.exists() or self.root.resolve() != self.root:
            return
        limit = time.time() - 86400
        for entry in self.root.iterdir():
            if not _ATTEMPT.fullmatch(entry.name) or entry.is_symlink() or not entry.is_dir():
                continue
            with suppress(OSError):
                if entry.stat().st_mtime < limit:
                    for file in entry.iterdir():
                        if file.is_file() and not file.is_symlink():
                            self.discard(file)
                    entry.rmdir()

    def snapshot(self, path, home, owner, *, filename=None, document=False, image=False):
        name = _name(filename or path.name)
        with _open_source(path, home, owner) as source:
            info = os.fstat(source.fileno())
            if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
                    or info.st_uid != os.geteuid() or info.st_mode & 0o022):
                raise Unsendable("文件权限或属主不安全，或文件为硬链接或非普通文件。")
            # A display name supplied by the gateway cannot disguise a scratch file.
            kind = _type(path if path.suffix.lower() == ".gif" else Path(name), source.read(_PROBE), document, image)
            source.seek(0)
            try:
                _size(kind, info.st_size)
            except PhoneError as exc:
                if kind == "native_gif" and exc.code == "media_too_large":
                    raise Unsendable(f"GIF 大小为 {info.st_size / (1 << 20):.2f} MiB，超过 5 MiB 上限，请压缩后重试。") from exc
                raise
            self.root.mkdir(mode=0o700, exist_ok=True)
            aux = self.root.stat()
            if (aux.st_mode & 0o077 or aux.st_uid != os.geteuid()
                    or self.root.resolve(strict=True) != self.root):
                raise Unsendable("附件私有缓存的目录权限或属主不安全。")
            target = self.root / secrets.token_hex(16) / name
            target.parent.mkdir(mode=0o700)
            try:
                digest = _copy(source, target, info)
                _check_snapshot(target, kind)
                for directory in (target.parent, self.root):
                    fd = os.open(directory, os.O_DIRECTORY | os.O_RDONLY)
                    try:
                        os.fsync(fd)
                    finally:
                        os.close(fd)
                return dict(type=kind, filename=name, path=str(target), sha256=digest)
            except BaseException:
                self.discard(target)
                raise


def has_media(extracted):
    return bool(extracted.images or extracted.media_files or extracted.local_files)


async def _snapshot(spool, *args, **kwargs):
    # A filesystem copy already running on a worker survives cancellation
    # of its waiter. Only this pre-commit worker can own the resulting file.
    task = asyncio.create_task(asyncio.to_thread(spool.snapshot, *args, **kwargs))
    try:
        return await asyncio.shield(task)
    except asyncio.CancelledError:
        def discard_completed(done):
            if not done.cancelled() and done.exception() is None:
                with suppress(OSError):
                    spool.discard(Path(done.result()["path"]))
        task.add_done_callback(discard_completed)
        raise


def _commit(service, pump, ticket, parts, owned):
    if pump.stage_parts(ticket.event, ticket.token, parts):
        return True
    for path in owned:
        service.spool.discard(path)
    return False


async def stage_response(service, ticket, event, extracted, content, *, quote=False):
    """Snapshot media before Hermes releases tool artifacts. Enqueue one batch even for captions."""
    from gateway.platforms.base import cache_image_from_url

    pump = service.pump
    if pump is None or await asyncio.to_thread(service.route, ticket.event) != ticket.token:
        return False
    home = service.profiles.path(ticket.profile)
    display = dict(zip(event.media_urls or [], event.media_filenames or []))
    # The Gateway may label an explicit user-facing audio attachment as
    # voice. Keep it as an ordinary document on this platform.
    document = extracted.force_document_attachments
    refs = [(p, False, document or voice is True) for p, voice in extracted.media_files]
    refs.extend((p, False, document) for p in extracted.local_files)
    refs.extend((url, True, document) for url, _ in extracted.images)
    parts = [dict(type="quote" if quote else "text", text=content)] if content else []
    seen = set()
    staged = []
    try:
        for ref, remote, as_document in refs:
            if ref in seen:
                continue
            seen.add(ref)
            if len(seen) > _MAX_PARTS:
                parts.append(dict(type="text", text="本次回复最多发送 10 个附件，请分批请求。"))
                break
            try:
                if remote:
                    if urlsplit(ref).scheme != "https":
                        raise Unsendable("远程图片只支持 HTTPS 地址。")
                    ext = Path(urlsplit(ref).path).suffix.lower()
                    ref = await cache_image_from_url(ref, ext if ext in (".jpeg", ".jpg", ".png", ".gif") else ".jpg", 0)
                item = await _snapshot(service.spool, Path(ref), home, ticket.owner,
                                       filename=display.get(ref), image=remote,
                                       document=as_document)
                parts.append(item)
                staged.append(Path(item["path"]))
            except Exception as exc:
                hint = attachment_hint(exc, video=not as_document and Path(ref).suffix.lower() == ".mp4")
                parts.append(dict(type="text", text=hint))
        # Once the worker thread owns the batch, cancellation must never delete
        # bytes that may already be referenced by a committed SQLite transaction.
        owned = staged
        staged = []
        return await asyncio.to_thread(_commit, service, pump, ticket, parts, owned)
    finally:
        for path in staged:
            service.spool.discard(path)
