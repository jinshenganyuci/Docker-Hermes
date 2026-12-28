"""Only the tested AMD64 manifest may become a release tag."""
from contextlib import redirect_stdout
import hashlib
from io import StringIO
import json
import os
import unittest
from unittest.mock import patch

from ci import index, resolve


class PromotionTests(unittest.TestCase):
    image = "ghcr.io/owner/example"
    tag = "v1.1.2-full-r3"
    sha = "c" * 40
    raw = b'{"layers":[{}]}'
    head = json.dumps({"object": {"sha": sha}}).encode()
    digest = "sha256:" + hashlib.sha256(raw).hexdigest()

    def setUp(self):
        env = dict(IMAGE=self.image, TAG=self.tag, GITHUB_SHA=self.sha, RUN_KEY="20-1",
                   DIGEST="sha256:" + "a" * 64, GITHUB_REPOSITORY="Owner/Example")
        self.enterContext(patch.dict(os.environ, env, clear=True))
        self.info = self.enterContext(patch.object(index, "call"))
        self.push = self.enterContext(patch.object(index.subprocess, "run"))
        self.verify = self.enterContext(patch.object(index, "verify_images"))
        self.out = self.enterContext(redirect_stdout(StringIO()))

    def test_same_immutable_manifest_for_all_tags(self):
        self.info.side_effect = [self.head, self.raw, self.raw + b"\n", self.raw, self.raw, self.raw]
        index.main()
        self.verify.assert_called_once_with(self.image, {"amd64": self.digest}, self.tag, self.sha, os.environ["DIGEST"])
        self.assertEqual(self.info.call_args_list[1].args[-1], self.image + ":ci-20-1-amd64")
        source = self.image + "@" + self.digest
        self.assertEqual(self.info.call_args_list[2].args[-3:], ("--prefer-index=false", "--dry-run", source))
        refs = [self.image + ":" + t for t in (self.tag, "sha-" + self.sha[:12], "latest")]
        self.push.assert_called_once_with(
            ["docker", "buildx", "imagetools", "create", "--prefer-index=false",
             "-t", refs[0], "-t", refs[1], "-t", refs[2], source], check=True)
        self.assertEqual([c.args[-1] for c in self.info.call_args_list[3:]], refs)
        self.assertEqual(self.out.getvalue().splitlines(), [r + " linux/amd64 " + self.digest for r in refs])

    def test_stale_head_or_index_fails_before_push(self):
        wrapped = b'{"manifests":[]}'
        for replies in ([b'{"object":{"sha":"stale"}}'], [self.head, wrapped], [self.head, self.raw, wrapped]):
            self.info.side_effect = replies
            with self.assertRaises((ValueError, SystemExit)):
                index.main()
            self.push.assert_not_called()

    def test_readback_must_match_byte_for_byte(self):
        self.info.side_effect = [self.head, self.raw, self.raw, self.raw, self.raw, self.raw + b"\n"]
        with self.assertRaisesRegex(ValueError, "latest"):
            index.main()

    def test_reject_unexpected_platform_before_query(self):
        with patch.object(resolve, "call") as lookup, self.assertRaises(ValueError):
            resolve.verify_images(self.image, {"other": self.digest}, self.tag, self.sha, "base")
        lookup.assert_not_called()
