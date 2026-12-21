"""Exercise real private spool files and the Hermes final-response handoff."""
import asyncio
import hashlib
from io import BytesIO
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from nas_modes import nas_file_modes
from test_inbound import picture
from test_phone_media import MP4_FTYP
from wechat_native.outbound import Spool, Unsendable, has_media, stage_response
from wechat_native.phone import PhoneError


@unittest.skipUnless(os.getenv("WECHAT_NATIVE_TEST_HERMES") == "1" and os.getenv("HERMES_HOME") == "/tmp/wn-check",
                     "requires disposable Docker-Hermes home")
class OutboundTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name).resolve()
        self.owner = root / "owner"
        self.home = self.owner / "profiles/alice"
        self.docs = self.home / "cache/documents"
        self.images = self.home / "cache/images"
        for directory in (self.docs, self.images, root / "state"):
            directory.mkdir(mode=0o700, parents=True)
        self.spool = Spool(root / "state")
        self.ticket = SimpleNamespace(event={"event_id": "e1"}, token="grant", profile="alice", owner=False)
        self.event = SimpleNamespace(media_urls=[], media_filenames=[])
        self.service = SimpleNamespace(spool=self.spool, pump=Mock(), route=Mock(return_value="grant"),
                                       profiles=SimpleNamespace(path=Mock(return_value=self.home)))
        self.service.pump.stage_parts.return_value = True

    @staticmethod
    def write(path, payload=b"test"):
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        path.write_bytes(payload)
        path.chmod(0o600)
        return path

    def assert_empty(self):
        if self.spool.root.exists():
            self.assertEqual(list(self.spool.root.iterdir()), [])

    @staticmethod
    def animation(frame_count, size):
        from PIL import Image

        with Image.new("RGB", size, "red") as red, Image.new("RGB", size, "blue") as blue:
            with BytesIO() as buffer:
                red.save(buffer, format="GIF", save_all=True, duration=80, loop=0,
                         append_images=[(blue, red)[index % 2] for index in range(frame_count - 1)])
                data = buffer.getvalue()
        with Image.open(BytesIO(data)) as gif:
            assert gif.n_frames == frame_count
        return data

    def x_gif_scratch(self, home=None):
        return (home or self.owner) / "cache/scratch/x-gif.aB33qT9_"

    def test_private_snapshots_preserve_names_hashes_and_original_animation(self):
        gif = picture("GIF", animated=True)
        for path, data, kind in (
                (self.images / "双帧 #1.GIF", gif, "native_gif"),
                (self.images / "renamed.png", gif, "native_gif"),
                (self.images / "图 2.png", picture("PNG"), "image"),
                (self.images / "photo.JPG", picture("JPEG"), "image"),
                (self.docs / "报价 Q2 #3 + & (副本).bin", bytes(range(256)) * 1200, "file")):
            with self.subTest(name=path.name):
                self.write(path, data)
                item = self.spool.snapshot(path, self.home, False)
                copy = Path(item["path"])
                self.assertEqual(item, dict(type=kind, filename=path.name, path=str(copy),
                                            sha256=hashlib.sha256(data).hexdigest()))
                self.assertEqual(copy.name, path.name)
                self.assertEqual(copy.parent.parent, self.spool.root)
                self.assertRegex(copy.parent.name, r"^[a-f0-9]{32}$")
                self.assertEqual(copy.stat().st_mode & 0o777, 0o600)
                self.assertEqual(copy.parent.stat().st_mode & 0o777, 0o700)
                path.write_bytes(b"changed after staging")
                self.assertEqual(copy.read_bytes(), data)
                self.spool.discard(copy)
                self.spool.discard(copy)
                self.assert_empty()
                self.assertEqual(path.read_bytes(), b"changed after staging")

    def test_nas_snapshot_is_not_executable(self):
        source = self.write(self.docs / "attachment.txt")
        with nas_file_modes():
            item = self.spool.snapshot(source, self.home, False)
        self.assertEqual(Path(item["path"]).stat().st_mode & 0o7777, 0o600)

    def test_reject_still_or_spoofed_images_and_unsafe_display_names(self):
        for name, data in (("still.gif", picture("GIF")), ("fake.gif", picture("PNG")),
                           ("bad.png", b"not an image")):
            with self.subTest(name=name), self.assertRaises(Unsendable):
                self.spool.snapshot(self.write(self.images / name, data), self.home, False)
            self.assert_empty()
        path = self.write(self.docs / "opaque")
        for name in ("../other", "a/b", "a\\b", "bad\nname", "遮\u202e蔽", "文" * 86):
            with self.subTest(name=name), self.assertRaises(PhoneError):
                self.spool.snapshot(path, self.home, False, filename=name)
        self.assert_empty()

    def test_refuse_other_profiles_hidden_paths_links_and_untrusted_modes(self):
        owner = self.write(self.owner / "cache/documents/owner.txt")
        local = self.write(self.docs / "allowed.txt")
        link = self.docs / "file-link"
        link.symlink_to(local)
        tree = self.docs / "dir-link"
        tree.symlink_to(owner.parent, target_is_directory=True)
        hard = self.docs / "hard-link"
        hard.hardlink_to(owner)
        public = self.write(self.docs / "writable.txt")
        public.chmod(0o620)
        paths = (self.write(self.owner / "cache/images/private.bin"), self.write(self.home / "memories/USER.md"),
                 self.write(self.docs / ".hidden/key"), self.write(self.docs / ".env"),
                 Path("relative.txt"), link, tree / owner.name, hard, public)
        for path in paths:
            with self.subTest(path=path), self.assertRaises(Unsendable):
                self.spool.snapshot(path, self.home, False)
        with self.assertRaises(Unsendable):
            self.spool.snapshot(local, self.owner, True)
        self.spool.root.mkdir()
        self.spool.root.chmod(0o755)
        with self.assertRaises(Unsendable):
            self.spool.snapshot(local, self.home, False)
        self.assert_empty()

    def test_x_gif_scratch_accepts_only_owner_native_gif_in_one_producer_directory(self):
        gif = picture("GIF", animated=True)
        scratch = self.x_gif_scratch()
        valid = self.write(scratch / "animation.gif", gif)
        writable = self.write(scratch / "writable.gif", gif)
        writable.chmod(0o620)
        file_link = scratch / "shortcut.gif"
        file_link.symlink_to(valid)
        linked_source = self.write(scratch / "linked-source.gif", gif)
        hard_link = scratch / "hardlink.gif"
        hard_link.hardlink_to(linked_source)
        directory_link = scratch.parent / "x-gif.link123"
        directory_link.symlink_to(scratch, target_is_directory=True)
        rejected = (
            (valid, self.owner, False, None),
            (self.write(self.x_gif_scratch(self.home) / "foreign.gif", gif), self.owner, True, None),
            (self.write(scratch.parent / "animation.gif", gif), self.owner, True, None),
            (self.write(scratch.parent / "other-maker/animation.gif", gif), self.owner, True, None),
            (self.write(scratch.parent / "x-gif.short/animation.gif", gif), self.owner, True, None),
            (self.write(scratch.parent / ("x-gif." + "A" * 33) / "animation.gif", gif), self.owner, True, None),
            (self.write(scratch.parent / "x-gif.a.b123/animation.gif", gif), self.owner, True, None),
            (self.write(scratch / "nested/animation.gif", gif), self.owner, True, None),
            (self.write(scratch / ".hidden.gif", gif), self.owner, True, None),
            (self.write(scratch / "fake-gif.gif", picture("PNG")), self.owner, True, "spoof.txt"),
            (self.write(scratch / "wrong-suffix.png", gif), self.owner, True, "spoof.gif"),
            (writable, self.owner, True, None),
            (file_link, self.owner, True, None),
            (hard_link, self.owner, True, None),
            (directory_link / valid.name, self.owner, True, None),
        )
        for path, home, owner, filename in rejected:
            with self.subTest(path=path, owner=owner, filename=filename):
                with self.assertRaises((Unsendable, PhoneError)):
                    self.spool.snapshot(path, home, owner, filename=filename)
                self.assert_empty()

    def test_sweep_only_expired_attempts_and_never_follow_links(self):
        source = self.write(self.docs / "keep.txt")
        old, fresh = (Path(self.spool.snapshot(source, self.home, False)["path"]) for _ in range(2))
        unrelated = self.write(self.spool.root / "unrelated/keep.txt")
        link = self.spool.root / ("e" * 32)
        link.symlink_to(self.docs, target_is_directory=True)
        expired = time.time() - 90000
        for directory in (old.parent, unrelated.parent, self.docs):
            os.utime(directory, (expired, expired))
        for path in (source, unrelated, link / source.name):
            with self.assertRaises(Unsendable):
                self.spool.discard(path)
        self.spool.sweep()
        self.assertFalse(old.parent.exists())
        self.assertTrue(link.is_symlink())
        for path in (source, unrelated, fresh):
            self.assertEqual(path.read_bytes(), b"test")

    async def stage(self, *files, local=(), urls=(), caption="", document=False, voices=(), quote=False):
        extracted = SimpleNamespace(media_files=[(str(path), path in voices) for path in files],
                                    local_files=list(map(str, local)), images=[(url, "") for url in urls],
                                    force_document_attachments=document)
        self.assertEqual(has_media(extracted), bool(files or local or urls))
        return await stage_response(self.service, self.ticket, self.event, extracted, caption, quote=quote)

    def parts(self):
        commit = self.service.pump.stage_parts
        commit.assert_called_once()
        event, token, parts = commit.call_args.args
        self.assertEqual((event, token), (self.ticket.event, self.ticket.token))
        return parts

    async def test_owner_x_gif_scratch_stages_original_animation_and_hash(self):
        self.ticket.owner = True
        self.ticket.profile = "default"
        self.service.profiles.path.return_value = self.owner
        gif = self.animation(37, (480, 480))
        source = self.write(self.x_gif_scratch() / "1234567890123456789.gif", gif)
        source.chmod(0o700)
        self.assertTrue(await self.stage(source, caption="动图"))
        self.service.profiles.path.assert_called_once_with("default")
        caption, animation = self.parts()
        self.assertEqual(caption, {"type": "text", "text": "动图"})
        copy = Path(animation["path"])
        self.assertEqual(animation, dict(type="native_gif", filename=source.name, path=str(copy),
                                         sha256=hashlib.sha256(gif).hexdigest()))
        self.assertEqual(copy.parent.parent, self.spool.root)
        self.assertEqual(copy.stat().st_mode & 0o777, 0o600)
        self.assertEqual(copy.read_bytes(), gif)
        self.assertEqual(source.read_bytes(), gif)

    async def test_gif_preflight_explains_reason_without_disclosing_attachment_paths(self):
        self.ticket.owner = True
        self.ticket.profile = "default"
        self.service.profiles.path.return_value = self.owner
        scratch = self.x_gif_scratch()
        gif = picture("GIF", animated=True)
        outside = self.write(scratch.parent / "other-maker/rejected-path.gif", gif)
        writable = self.write(scratch / "rejected-permission.gif", gif)
        writable.chmod(0o620)
        still = self.write(scratch / "rejected-still.gif", picture("GIF"))
        fake = self.write(scratch / "rejected-format.gif", picture("PNG"))
        truncated = self.write(scratch / "rejected-damaged.gif", b"GIF89a")
        frames = self.write(scratch / "rejected-frames.gif", self.animation(241, (8, 8)))
        large = self.write(scratch / "rejected-bytes.gif", gif)
        with large.open("ab") as stream:
            stream.truncate((5 << 20) + 1)
        sources = (outside, writable, still, fake, truncated, frames, large)
        self.assertTrue(await self.stage(*sources))
        parts = self.parts()
        self.assertEqual(len(parts), len(sources))
        for part, reason in zip(parts, ("目录", "权限", "单帧", "格式|损坏", "格式|损坏", "240 帧", "5 MiB")):
            with self.subTest(reason=reason):
                self.assertEqual(part["type"], "text")
                self.assertRegex(part["text"], reason)
                self.assertNotIn(str(self.owner), part["text"])
                for path in sources:
                    self.assertNotIn(path.name, part["text"])
        self.assert_empty()

    async def test_explicit_audio_is_an_unchanged_document_and_never_becomes_a_voice_action(self):
        path = self.write(self.home / "cache/audio/我的录音.wav", b"original audio")
        video = self.write(self.home / "cache/videos/example.mp4", MP4_FTYP)
        self.assertTrue(await self.stage(path, video, voices=(path,), caption="说明", quote=True))
        caption, audio, clip = self.parts()
        self.assertEqual((caption["type"], audio["type"], clip["type"]), ("quote", "file", "video"))
        self.assertEqual(audio["filename"], path.name)
        self.assertEqual(audio["sha256"], hashlib.sha256(path.read_bytes()).hexdigest())
        self.assertEqual(Path(audio["path"]).read_bytes(), path.read_bytes())

    async def test_video_corruption_does_not_fall_back_to_a_file(self):
        bad = self.write(self.home / "cache/videos/bad.mp4", b"not mp4")
        self.assertTrue(await self.stage(bad))
        notice, = self.parts()
        self.assertEqual(notice["type"], "text")
        self.assertIn("视频未发送", notice["text"])
        self.assert_empty()
        self.assertEqual(self.spool.snapshot(bad, self.home, False, document=True)["type"], "file")

    async def test_one_ordered_batch_deduplicates_references_and_restores_document_name(self):
        gif = self.write(self.images / "动画.gif", picture("GIF", animated=True))
        doc = self.write(self.docs / "wn_opaque.txt", "原文".encode())
        name = "产品 A #1 + & (中文).txt"
        self.event.media_urls, self.event.media_filenames = [str(doc)], [name]
        png = self.write(self.images / "from_url.png", picture("PNG"))
        url = "https://example.invalid/image.png?token=local"
        with patch("gateway.platforms.base.cache_image_from_url", return_value=str(png)) as cache:
            self.assertTrue(await self.stage(gif, gif, local=(doc, gif), urls=(url, url), caption="附件"))
            cache.assert_awaited_once_with(url, ".png", 0)
        self.service.profiles.path.assert_called_once_with("alice")
        caption, animation, document, image = self.parts()
        self.assertEqual(caption, {"type": "text", "text": "附件"})
        for item, path, kind, display in ((animation, gif, "native_gif", gif.name),
                                          (document, doc, "file", name), (image, png, "image", png.name)):
            self.assertEqual((item["type"], item["filename"]), (kind, display))
            self.assertEqual(Path(item["path"]).read_bytes(), path.read_bytes())

    async def test_force_document_keeps_native_animation_and_no_empty_caption(self):
        image = self.write(self.images / "image.png", picture("PNG"))
        gif = self.write(self.images / "moving.gif", picture("GIF", animated=True))
        self.assertTrue(await self.stage(image, gif, document=True))
        self.assertEqual([part["type"] for part in self.parts()], ["file", "native_gif"])

    async def test_revoked_ticket_stops_before_any_io_or_commit(self):
        self.service.route.return_value = "regranted"
        with patch("gateway.platforms.base.cache_image_from_url") as cache:
            self.assertFalse(await self.stage(self.docs / "unused", urls=["https://example.invalid/img.png"]))
            cache.assert_not_awaited()
        self.service.profiles.path.assert_not_called()
        self.service.pump.stage_parts.assert_not_called()
        self.assert_empty()

    async def test_denied_content_has_safe_hints_and_never_leaks_a_path_or_url(self):
        secret = self.write(self.owner / "cache/documents/owner-private.txt")
        large = self.write(self.images / "oversize.gif", picture("GIF", animated=True))
        with large.open("ab") as stream:
            stream.truncate((5 << 20) + 1)
        with patch("gateway.platforms.base.cache_image_from_url") as cache:
            self.assertTrue(await self.stage(secret, large, urls=["http://example.invalid/secret.png"]))
            cache.assert_not_awaited()
        parts = self.parts()
        self.assertEqual(len(parts), 3)
        self.assertIn("5 MiB", parts[1]["text"])
        for item in parts:
            self.assertEqual(item["type"], "text")
            self.assertIn("附件未发送", item["text"])
            self.assertNotIn(str(self.owner), item["text"])
            self.assertNotIn(secret.name, item["text"])
            self.assertNotIn("example.invalid", item["text"])
        self.assert_empty()

    async def test_rejected_batch_and_precommit_cancellation_discard_unowned_files(self):
        source = self.write(self.docs / "keep.txt")
        self.service.pump.stage_parts.return_value = False
        self.assertFalse(await self.stage(source, caption="not accepted"))
        self.assert_empty()
        with patch("gateway.platforms.base.cache_image_from_url", side_effect=asyncio.CancelledError):
            with self.assertRaises(asyncio.CancelledError):
                await self.stage(source, urls=["https://example.invalid/other.png"])
        self.service.pump.stage_parts.assert_called_once()
        self.assert_empty()
        self.assertTrue(source.is_file())

    async def test_cancelled_snapshot_is_reclaimed_when_copy_finishes(self):
        entered, release, discarded = threading.Event(), threading.Event(), threading.Event()
        copy, remove = self.spool.snapshot, self.spool.discard
        def slow_copy(*args, **kwargs):
            entered.set()
            assert release.wait(5)
            return copy(*args, **kwargs)
        def cleanup(path):
            remove(path)
            discarded.set()
        with patch.object(self.spool, "snapshot", slow_copy), patch.object(self.spool, "discard", cleanup):
            task = asyncio.create_task(self.stage(self.write(self.docs / "slow.bin")))
            try:
                self.assertTrue(await asyncio.to_thread(entered.wait, 5))
                task.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await task
            finally:
                release.set()
            self.assertTrue(await asyncio.to_thread(discarded.wait, 5))
        self.assert_empty()
        self.service.pump.stage_parts.assert_not_called()

    async def test_cancellation_during_commit_cannot_delete_queued_bytes(self):
        entered, release, finished = threading.Event(), threading.Event(), threading.Event()

        def commit(*_):
            entered.set()
            try:
                return release.wait(5)
            finally:
                finished.set()

        self.service.pump.stage_parts.side_effect = commit
        task = asyncio.create_task(self.stage(self.write(self.docs / "keep.txt")))
        try:
            self.assertTrue(await asyncio.to_thread(entered.wait, 3))
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task
        finally:
            release.set()
        self.assertTrue(await asyncio.to_thread(finished.wait, 3))
        self.assertEqual(Path(self.parts()[0]["path"]).read_bytes(), b"test")
