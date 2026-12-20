#!/usr/bin/env python3
"""Merge one bot-generated PR only after its exact reviewed bytes passed CI."""

from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import subprocess
import sys

if __package__:
    from .bundle import fingerprint
    from .patch_pr import FILES, REPOSITORY, SHA, read_patch, tree
    from .candidate import BASE
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from bundle import fingerprint
    from patch_pr import FILES, REPOSITORY, SHA, read_patch, tree
    from candidate import BASE


class GateError(ValueError):
    pass


def require(ok, message):
    if not ok:
        raise GateError(message)


@dataclass(frozen=True)
class Target:
    repo: str
    base: str
    head: str
    tree: str
    branch: str
    pr: str
    run: str

    @classmethod
    def from_env(cls):
        env = os.environ
        repo, base, head, commit_tree, branch, pr, run = (
            env[name] for name in ("GITHUB_REPOSITORY", "GITHUB_SHA", "PR_HEAD", "PR_TREE",
                                   "PR_BRANCH", "PR_NUMBER", "CHECK_RUN")
        )
        require(env["GITHUB_REF"] == "refs/heads/main" and REPOSITORY.fullmatch(repo), "Unexpected repository or ref.")
        require(all(SHA.fullmatch(s) for s in (base, head, commit_tree)) and base != head, "Invalid Git objects.")
        run_id, attempt = (env[name] for name in ("GITHUB_RUN_ID", "GITHUB_RUN_ATTEMPT"))
        require(all(re.fullmatch(r"[1-9][0-9]{0,19}", s) for s in (pr, run, run_id, attempt)), "Invalid run or PR identity.")
        desktop = env["DESKTOP"]
        require(BASE.fullmatch(desktop), "Unexpected upstream desktop.")
        version = desktop.split(":")[1].split("-")[0]
        key = version + "-" + desktop.rsplit(":", 1)[-1][:16]
        require(env["REPAIR_KEY"] == key and branch in (f"repair/{key}", f"repair/{key}-{run_id}-{attempt}"),
                "Unexpected repair branch.")
        return cls(repo, base, head, commit_tree, branch, pr, run)


def gh(path, body=None, method=None):
    args = ["gh", "api", "--hostname", "github.com", path]
    if body is not None:
        args += ["--method", method or "POST", "--input", "-"]
    return json.loads(subprocess.check_output(
        args, input=json.dumps(body).encode() if body is not None else None,
        stderr=subprocess.PIPE, timeout=45,
    ))


def verify_tree(fetch, target, candidate):
    def children(commit, expected):
        require(commit["sha"] == expected, "Unexpected commit object.")
        entries = tree(fetch, commit["tree"]["sha"])
        return {row["path"]: (row["mode"], row["type"], row["sha"]) for row in entries}

    base = children(fetch("git/commits/" + target.base), target.base)
    commit = fetch("git/commits/" + target.head)
    require(commit["tree"]["sha"] == target.tree and [p["sha"] for p in commit["parents"]] == [target.base],
            "The repair commit changed or has unexpected ancestry.")
    head = children(commit, target.head)
    bm, bt, bi = base.pop("image")
    hm, ht, hi = head.pop("image")
    require((bm, bt, hm, ht) == ("040000", "tree", "040000", "tree") and base == head and bi != hi,
            "The repair commit changed files outside the image patch directory.")
    def other_files(image):
        return {row["path"]: row for row in tree(fetch, image) if row["path"] not in FILES}
    require(other_files(bi) == other_files(hi), "The repair commit contains extra image changes.")
    data = read_patch(fetch, target.head)
    require(all((candidate / name).read_bytes() == data[name] for name in FILES),
            "The PR bytes differ from the independently approved candidate.")


def verify_checks(fetch, target):
    run = fetch("actions/runs/" + target.run)
    require(str(run["id"]) == target.run and run["head_sha"] == target.head and run["head_branch"] == target.branch
            and run["event"] == "workflow_dispatch" and run["path"].split("@", 1)[0] == ".github/workflows/review.yml"
            and run["head_repository"]["full_name"].casefold() == target.repo.casefold()
            and run["status"] == "completed" and run["conclusion"] == "success", "The exact PR workflow did not pass.")
    jobs = fetch(f"actions/runs/{target.run}/jobs?per_page=100")
    require(jobs["total_count"] == len(jobs["jobs"]) == 1, "The required test job is missing or ambiguous.")
    job = jobs["jobs"][0]
    require(job["name"] == "test" and job["head_sha"] == target.head and job["status"] == "completed"
            and job["conclusion"] == "success", "The required PR test did not run successfully.")
    runs = fetch(f"commits/{target.head}/check-runs?filter=all&per_page=100")
    checks = runs["check_runs"]
    require(runs["total_count"] == len(checks) and checks and all(
        check["head_sha"] == target.head and check["status"] == "completed" and check["conclusion"] == "success"
        for check in checks
    ), "A PR check is absent, unfinished, or unsuccessful.")
    require(any(check["url"] == job["check_run_url"] and check["name"] == "test"
                and check["app"]["slug"] == "github-actions" for check in checks), "The passing check is not from the required run.")
    statuses = fetch(f"commits/{target.head}/status?per_page=100")
    require(statuses["total_count"] == len(statuses["statuses"])
            and all(s["state"] == "success" for s in statuses["statuses"]), "A commit status is unfinished or unsuccessful.")


def verify_pr(fetch, target, draft, node=None):
    pr = fetch("pulls/" + target.pr)
    require(str(pr["number"]) == target.pr and pr["user"]["login"] == "github-actions[bot]"
            and pr["user"]["type"] == "Bot" and pr["state"] == "open" and pr["merged"] is False
            and pr["draft"] is draft and (node is None or pr["node_id"] == node)
            and pr["base"]["ref"] == "main" and pr["base"]["sha"] == target.base
            and pr["head"]["ref"] == target.branch and pr["head"]["sha"] == target.head
            and all(pr[side]["repo"]["full_name"].casefold() == target.repo.casefold() for side in ("base", "head"))
            and pr["mergeable"] is True and pr["mergeable_state"] in ({"draft", "clean"} if draft else {"clean"}),
            "The bot PR is stale, changed, or blocked.")
    reviews = fetch(f"pulls/{target.pr}/reviews?per_page=100")
    require(len(reviews) < 100 and all(review["state"] != "CHANGES_REQUESTED" for review in reviews),
            "A reviewer blocked this PR, or its review history could not be verified.")
    return pr["node_id"]


READY = """mutation($id:ID!) {
  markPullRequestReadyForReview(input:{pullRequestId:$id}) {
    pullRequest { id isDraft headRefOid baseRefOid }
  }
}"""


def run(target, candidate, approval):
    require(re.fullmatch(r"[a-f0-9]{64}", approval) and fingerprint(candidate) == approval,
            "Independent approval does not match the candidate.")
    prefix = "repos/" + target.repo + "/"
    def fetch(path):
        return gh(prefix + path)
    def tip():
        return fetch("git/ref/heads/main")["object"]["sha"]

    require(tip() == target.base, "Main advanced before validation.")
    verify_tree(fetch, target, candidate)
    node = verify_pr(fetch, target, draft=True)
    verify_checks(fetch, target)
    require(tip() == target.base, "Main advanced before marking the PR ready.")
    ready = gh("graphql", {"query": READY, "variables": {"id": node}})
    require(not ready.get("errors"), "GitHub did not mark the PR ready.")
    result = ready["data"]["markPullRequestReadyForReview"]["pullRequest"]
    require(result == {"id": node, "isDraft": False, "headRefOid": target.head, "baseRefOid": target.base},
            "The PR changed while it was marked ready.")
    verify_checks(fetch, target)
    verify_pr(fetch, target, draft=False, node=node)
    require(tip() == target.base, "Main advanced before merge.")
    merged = gh(prefix + f"pulls/{target.pr}/merge", {"sha": target.head, "merge_method": "merge"}, method="PUT")
    sha = merged.get("sha") or ""
    require(merged.get("merged") is True and SHA.fullmatch(sha), "GitHub declined the normal merge.")
    # GitHub's merge endpoint locks the head, not the base. A race on main must block release.
    commit = fetch("git/commits/" + sha)
    require(commit["sha"] == sha and commit["tree"]["sha"] == target.tree
            and [p["sha"] for p in commit["parents"]] == [target.base, target.head] and tip() == sha,
            "The merge exists but its tree, parents, or main tip differ. Publication blocked.")
    return sha


def main():
    out = Path(os.environ["GITHUB_OUTPUT"])
    commit = run(Target.from_env(), Path("candidate"), os.environ["APPROVED"])
    with out.open("a", encoding="utf-8") as stream:
        print("merged=" + commit, file=stream)
    print("Merged verified repair at " + commit)


if __name__ == "__main__":
    try:
        main()
    except GateError as exc:
        sys.exit(str(exc))
    except Exception:
        sys.exit("The GitHub merge gate could not verify all prerequisites. Publication blocked.")
