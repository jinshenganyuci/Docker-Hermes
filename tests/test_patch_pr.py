"""Offline tests for the trusted PR patch data reader."""

import base64
import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from ci import patch_pr


class PatchPRTest(unittest.TestCase):
    def setUp(self):
        self.head, self.root, self.image = (c * 40 for c in "abc")
        self.expected = {name: f"fixture for {name}\n".encode() for name in patch_pr.FILES}
        self.repo = "owner/project"
        self.rows = []
        self.responses = {
            "git/commits/" + self.head: {"sha": self.head, "tree": {"sha": self.root}},
            "git/trees/" + self.root: {"sha": self.root, "truncated": False, "tree": [
                {"path": "image", "mode": "040000", "type": "tree", "sha": self.image},
                {"path": ".github", "mode": "040000", "type": "tree", "sha": "d" * 40},
            ]},
            "git/trees/" + self.image: {"sha": self.image, "truncated": False, "tree": self.rows},
        }
        for name, data in self.expected.items():
            sha = hashlib.sha1(f"blob {len(data)}\0".encode() + data).hexdigest()
            self.rows.append({"path": name, "mode": "100644", "type": "blob", "sha": sha, "size": len(data)})
            self.responses["git/blobs/" + sha] = {"encoding": "base64", "sha": sha, "size": len(data),
                                                 "content": base64.encodebytes(data).decode("ascii")}
        self.fetch = Mock(side_effect=self.responses.__getitem__)

    def test_reads_only_expected_objects_at_exact_sha(self):
        self.assertEqual(patch_pr.read_patch(self.fetch, self.head), self.expected)
        self.assertEqual([call.args[0] for call in self.fetch.call_args_list], list(self.responses))
        self.fetch.reset_mock()
        with self.assertRaises(ValueError):
            patch_pr.read_patch(self.fetch, "refs/heads/main")
        self.fetch.assert_not_called()

    def test_rejects_symlink_submodule_executable_missing_and_large_files(self):
        original = self.rows[0].copy()
        for fields in ({"mode": "120000"}, {"mode": "100755"}, {"mode": "160000", "type": "commit"},
                       {"path": "unknown"}, {"size": 65537}, {"size": True}):
            self.rows[0] = dict(original, **fields)
            self.fetch.reset_mock()
            with self.assertRaises(ValueError):
                patch_pr.read_patch(self.fetch, self.head)
            self.assertEqual(self.fetch.call_count, 3)
        self.rows[0] = original
        self.rows.append(original.copy())
        with self.assertRaises(ValueError):
            patch_pr.read_patch(self.fetch, self.head)

    def test_rejects_wrong_commit_truncated_tree_and_tampered_blob(self):
        commit = self.responses["git/commits/" + self.head]
        commit["sha"] = "0" * 40
        with self.assertRaises(ValueError):
            patch_pr.read_patch(self.fetch, self.head)
        commit["sha"] = self.head
        tree = self.responses["git/trees/" + self.image]
        tree["truncated"] = True
        with self.assertRaises(ValueError):
            patch_pr.read_patch(self.fetch, self.head)
        tree["truncated"] = False
        blob = self.responses["git/blobs/" + self.rows[0]["sha"]]
        tampered = b"X" * (blob["size"] - 1) + b"\n"
        blob["content"] = base64.b64encode(tampered).decode()
        with self.assertRaises(ValueError):
            patch_pr.read_patch(self.fetch, self.head)

    @patch("ci.patch_pr.http.client.HTTPSConnection")
    def test_get_does_not_follow_redirects_or_send_auth_for_public_fork(self, connection):
        conn = connection.return_value
        response = conn.getresponse.return_value
        url = "git/blobs/" + self.head
        response.status = 301
        with self.assertRaises(ValueError):
            patch_pr.get(self.repo, "fixture", url)
        conn.request.assert_called_once()
        self.assertEqual(connection.call_args.args, ("api.github.com",))
        self.assertEqual(conn.request.call_args.args, ("GET", f"/repos/{self.repo}/{url}"))
        response.read.assert_not_called()
        response.status = 200
        response.read.return_value = b'{}'
        self.assertEqual(patch_pr.get("public-fork/project", None, url), {})
        self.assertNotIn("Authorization", conn.request.call_args.kwargs["headers"])
        connection.reset_mock()
        for repo, ref in (("owner/../wrong", url), ("owner/..", url), (self.repo, "git/tags/main")):
            with self.assertRaises(ValueError):
                patch_pr.get(repo, "fixture", ref)
        connection.assert_not_called()

    @patch("ci.patch_pr.get")
    def test_validated_pr_payload_and_public_fork_scope(self, get):
        get.side_effect = lambda _, __, endpoint: self.responses[endpoint]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            event = root / "event.json"
            event.write_text(json.dumps({"pull_request": {
                "base": {"ref": "main", "repo": {"full_name": self.repo}, "sha": self.root},
                "head": {"repo": {"full_name": "fork/project"}, "sha": self.head},
            }}))
            with patch.dict(os.environ, {
                "GITHUB_EVENT_PATH": str(event), "GITHUB_EVENT_NAME": "pull_request_target",
                "GITHUB_REPOSITORY": self.repo, "GH_TOKEN": "fixture", "RUNNER_TEMP": tmp,
            }, clear=True):
                patch_pr.main()
                self.assertTrue(all(c.args[:2] == ("fork/project", None) for c in get.call_args_list))
                self.assertEqual({f.name: f.read_bytes() for f in (root / "pr-patch").iterdir()}, self.expected)
                with self.assertRaises(FileExistsError):
                    patch_pr.main()


if __name__ == "__main__":
    unittest.main()
