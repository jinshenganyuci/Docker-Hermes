"""Offline verification of the bot merge prerequisites and mutation ordering."""

from contextlib import contextmanager
import copy
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from ci import merge


BASE, HEAD, TREE, MERGED = (s * 40 for s in "abcd")
REPO = "owner/repo"
KEY = "v1.0.8-" + "3" * 16
BRANCH = "repair/" + KEY
DESKTOP = "docker.io/nousresearch/hermes-agent:v1.0.8-desktop@sha256:" + "3" * 64
APPROVED = "4" * 64
PR, RUN = "31", "81"
NODE = "mock-node"
TARGET = merge.Target(REPO, BASE, HEAD, TREE, BRANCH, PR, RUN)
REPO_OBJ = {"full_name": REPO}
APP = {"slug": "github-actions"}
PR_API = f"pulls/{PR}"
RUN_API = f"actions/runs/{RUN}"
JOBS_API = RUN_API + "/jobs?per_page=100"
CHECKS_API = f"commits/{HEAD}/check-runs?filter=all&per_page=100"
STATUS_API = f"commits/{HEAD}/status?per_page=100"
REF_API = "git/ref/heads/main"
CHECK_URL = "https://api.github.com/repos/owner/repo/check-runs/27"


class GitHubFixture:
    def __init__(self):
        self.ready = False
        self.merged = False
        self.writes = []
        self.overrides = {}
        self.check = dict(head_sha=HEAD, name="test", status="completed", conclusion="success")

    def request(self, path, body=None, method=None):
        if path == "graphql":
            self.writes.append(path)
            assert body == {"query": merge.READY, "variables": {"id": NODE}}
            self.ready = True
            return {"data": {"markPullRequestReadyForReview": {"pullRequest": {
                "id": NODE, "isDraft": False, "headRefOid": HEAD, "baseRefOid": BASE,
            }}}}
        prefix = "repos/" + REPO + "/"
        if not path.startswith(prefix):
            raise AssertionError(path)
        endpoint = path[len(prefix):]
        if endpoint in self.overrides:
            custom = self.overrides[endpoint]
            return custom() if callable(custom) else custom
        if endpoint == REF_API:
            return {"object": {"sha": MERGED if self.merged else BASE}}
        if endpoint == PR_API:
            return {"number": int(PR), "state": "open", "merged": False, "draft": not self.ready, "node_id": NODE,
                    "user": {"login": "github-actions[bot]", "type": "Bot"}, "mergeable": True,
                    "mergeable_state": "clean" if self.ready else "draft",
                    "base": {"ref": "main", "sha": BASE, "repo": REPO_OBJ},
                    "head": {"ref": BRANCH, "sha": HEAD, "repo": REPO_OBJ}}
        if endpoint == PR_API + "/reviews?per_page=100":
            return []
        if endpoint == RUN_API:
            return {"id": int(RUN), "head_sha": HEAD, "head_branch": BRANCH, "head_repository": REPO_OBJ,
                    "event": "workflow_dispatch", "path": ".github/workflows/review.yml@refs/heads/" + BRANCH,
                    "status": "completed", "conclusion": "success"}
        if endpoint == JOBS_API:
            return {"total_count": 1, "jobs": [dict(self.check, check_run_url=CHECK_URL)]}
        if endpoint == CHECKS_API:
            return {"total_count": 1, "check_runs": [dict(self.check, url=CHECK_URL, app=APP)]}
        if endpoint == STATUS_API:
            return {"total_count": 0, "statuses": []}
        if endpoint == PR_API + "/merge":
            self.writes.append(endpoint)
            assert self.ready and method == "PUT" and body == {"sha": HEAD, "merge_method": "merge"}
            self.merged = True
            return {"merged": True, "sha": MERGED}
        if endpoint == "git/commits/" + MERGED:
            return {"sha": MERGED, "parents": [{"sha": BASE}, {"sha": HEAD}], "tree": {"sha": TREE}}
        raise AssertionError(endpoint)

    def response(self, endpoint):
        return copy.deepcopy(self.request("repos/" + REPO + "/" + endpoint))


@contextmanager
def remote_fixture():
    git = GitHubFixture()
    with patch.object(merge, "gh", side_effect=git.request), patch.object(merge, "verify_tree") as verify_tree,             patch.object(merge, "fingerprint", return_value=APPROVED):
        yield git, verify_tree


class MergeTest(unittest.TestCase):
    def test_success_is_head_locked_and_post_verified(self):
        with remote_fixture() as (git, verify_tree):
            self.assertEqual(merge.run(TARGET, Path("candidate"), APPROVED), MERGED)
        self.assertEqual(git.writes, ["graphql", PR_API + "/merge"])
        verify_tree.assert_called_once()

    def test_approval_or_main_change_blocks_all_mutation(self):
        with remote_fixture() as (git, verify_tree):
            with self.assertRaises(merge.GateError):
                merge.run(TARGET, Path("candidate"), "5" * 64)
            git.overrides[REF_API] = {"object": {"sha": MERGED}}
            with self.assertRaises(merge.GateError):
                merge.run(TARGET, Path("candidate"), APPROVED)
        self.assertFalse(git.writes)
        verify_tree.assert_not_called()

    def test_wrong_workflow_run_or_job_blocks_ready(self):
        for endpoint, changes in (
            (RUN_API, {"head_sha": BASE}), (RUN_API, {"event": "pull_request"}),
            (RUN_API, {"head_branch": "other"}), (RUN_API, {"path": ".github/workflows/desktop.yml"}),
            (RUN_API, {"conclusion": "failure"}), (RUN_API, {"status": "waiting"}),
            (JOBS_API, {"jobs": [], "total_count": 0}),
            (JOBS_API, {"jobs": [dict(GitHubFixture().check, name="test", conclusion="skipped")]}),
            (CHECKS_API, {"total_count": 0, "check_runs": []}),
            (CHECKS_API, {"check_runs": [dict(GitHubFixture().check, url="https://wrong.invalid", app=APP)]}),
            (STATUS_API, {"total_count": 1, "statuses": [{"state": "pending"}]}),
        ):
            with self.subTest(endpoint=endpoint, changes=changes), remote_fixture() as (git, _):
                git.overrides[endpoint] = dict(git.response(endpoint), **changes)
                with self.assertRaises(merge.GateError):
                    merge.run(TARGET, Path("candidate"), APPROVED)
                self.assertFalse(git.writes)

    def test_unexpected_pr_owner_head_or_review_blocks_ready(self):
        for changes in ({"user": {"login": "owner", "type": "User"}}, {"state": "closed"},
                        {"draft": False}, {"head": {"ref": BRANCH, "sha": MERGED, "repo": REPO_OBJ}},
                        {"mergeable_state": "blocked"}):
            with self.subTest(changes=changes), remote_fixture() as (git, _):
                git.overrides[PR_API] = dict(git.response(PR_API), **changes)
                with self.assertRaises(merge.GateError):
                    merge.run(TARGET, Path("candidate"), APPROVED)
                self.assertFalse(git.writes)
        with remote_fixture() as (git, _):
            git.overrides[PR_API + "/reviews?per_page=100"] = [{"state": "CHANGES_REQUESTED"}]
            with self.assertRaises(merge.GateError):
                merge.run(TARGET, Path("candidate"), APPROVED)
            self.assertFalse(git.writes)

    def test_recheck_after_ready_stops_merge(self):
        with remote_fixture() as (git, _):
            successful = git.response(CHECKS_API)
            git.overrides[CHECKS_API] = lambda: {"total_count": 0, "check_runs": []} if git.ready else successful
            with self.assertRaises(merge.GateError):
                merge.run(TARGET, Path("candidate"), APPROVED)
        self.assertEqual(git.writes, ["graphql"])

    def test_main_race_detected_before_publishing_merge_sha(self):
        with remote_fixture() as (git, _):
            git.overrides[REF_API] = lambda: {"object": {"sha": HEAD if git.merged else BASE}}
            with self.assertRaisesRegex(merge.GateError, "Publication blocked"):
                merge.run(TARGET, Path("candidate"), APPROVED)
        self.assertTrue(git.merged)

    def test_candidate_tree_requires_only_the_approved_files(self):
        def ptr(path, sha, directory=False):
            return dict(path=path, sha=sha, mode="040000" if directory else "100644", type="tree" if directory else "blob")

        test_sha, old_tree, new_tree, old_image, new_image = (s * 40 for s in "ef012")
        objects = {f"git/commits/{BASE}": {"sha": BASE, "tree": {"sha": old_tree}},
                   f"git/commits/{HEAD}": {"sha": HEAD, "parents": [{"sha": BASE}], "tree": {"sha": new_tree}}}
        for sha, entries in (
            (old_tree, [ptr(".github", test_sha, True), ptr("image", old_image, True)]),
            (new_tree, [ptr(".github", test_sha, True), ptr("image", new_image, True)]),
            (old_image, [ptr("test_tiers.py", test_sha)]), (new_image, [ptr("test_tiers.py", test_sha)]),
        ):
            objects["git/trees/" + sha] = {"sha": sha, "tree": entries, "truncated": False}
        data = {name: b"patch content\n" for name in merge.FILES}
        with tempfile.TemporaryDirectory() as directory, patch.object(merge, "read_patch", return_value=data):
            root = Path(directory)
            for name, content in data.items():
                (root / name).write_bytes(content)
            target = merge.Target(REPO, BASE, HEAD, new_tree, BRANCH, PR, RUN)
            merge.verify_tree(objects.__getitem__, target, root)
            (root / "tiers.patch").write_bytes(b"wrong")
            with self.assertRaisesRegex(merge.GateError, "bytes differ"):
                merge.verify_tree(objects.__getitem__, target, root)
            objects["git/trees/" + new_image]["tree"].append(ptr("install.sh", test_sha))
            with self.assertRaisesRegex(merge.GateError, "extra image changes"):
                merge.verify_tree(objects.__getitem__, target, root)
            objects["git/trees/" + new_tree]["tree"].append(ptr("README.md", test_sha))
            with self.assertRaisesRegex(merge.GateError, "outside"):
                merge.verify_tree(objects.__getitem__, target, root)

    def test_read_target_rejects_non_main_or_another_repair_branch(self):
        env = {"GITHUB_REPOSITORY": REPO, "GITHUB_SHA": BASE, "GITHUB_REF": "refs/heads/main", "GITHUB_RUN_ID": "71",
               "GITHUB_RUN_ATTEMPT": "2", "PR_HEAD": HEAD, "PR_TREE": TREE, "PR_BRANCH": BRANCH, "PR_NUMBER": PR,
               "CHECK_RUN": RUN, "DESKTOP": DESKTOP, "REPAIR_KEY": KEY}
        with patch.dict(os.environ, env, clear=True):
            self.assertEqual(merge.Target.from_env(), TARGET)
            os.environ["PR_BRANCH"] = BRANCH + "-71-2"
            self.assertEqual(merge.Target.from_env().branch, BRANCH + "-71-2")
            for key, bad in (("GITHUB_REF", "refs/heads/other"), ("PR_BRANCH", BRANCH + "-70-2"),
                             ("REPAIR_KEY", "v1.2.3-" + "3" * 16), ("PR_NUMBER", "0"), ("PR_HEAD", "traversal")):
                with patch.dict(os.environ, {key: bad}):
                    with self.assertRaises(merge.GateError):
                        merge.Target.from_env()


if __name__ == "__main__":
    unittest.main()
