"""Dispatch one pinned review or post-merge release using the repository token."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time

if __package__:
    from .candidate import BASE
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from candidate import BASE


def api(path, payload=None):
    cmd = ["gh", "api", "-H", "X-GitHub-Api-Version: 2026-03-10",
           "repos/" + os.environ["GITHUB_REPOSITORY"] + "/" + path]
    if payload is not None:
        cmd += ["--method", "POST", "--input", "-"]
    return json.loads(subprocess.check_output(cmd, timeout=45,
                      input=None if payload is None else json.dumps(payload).encode()))


def dispatch(kind):
    env = os.environ
    sha, desktop = env["TARGET_SHA"], env["DESKTOP"]
    if (env["GITHUB_REF"] != "refs/heads/main" or not BASE.fullmatch(desktop)
            or not re.fullmatch("[a-f0-9]{40}", sha)):
        raise ValueError("Not a pinned main workflow")
    inputs = {"expected_sha": sha, "expected_desktop": desktop}
    if kind == "review":
        branch = env["PR_BRANCH"]
        if not re.fullmatch(r"repair/v[0-9]+\.[0-9]+\.[0-9]+-[a-f0-9]{16}(?:-[0-9]+-[0-9]+)?", branch):
            raise ValueError("Unexpected review branch")
        workflow = "review.yml"
    elif kind == "release":
        branch, workflow = "main", "desktop.yml"
        inputs["mode"] = "release"
    else:
        raise ValueError("Unknown dispatch")
    if api("git/ref/heads/" + branch)["object"]["sha"] != sha:
        raise ValueError("Branch moved before dispatch")
    record = api(f"actions/workflows/{workflow}/dispatches", {"ref": branch, "inputs": inputs})
    run = record["workflow_run_id"]
    if type(run) is not int or run <= 0:
        raise ValueError("Missing workflow run ID")
    url = f'https://github.com/{env["GITHUB_REPOSITORY"]}/actions/runs/{run}'
    print("Dispatched", url, flush=True)
    with Path(env["GITHUB_STEP_SUMMARY"]).open("a") as summary:
        print(f"[{kind} for {sha}]({url})", file=summary)
    if kind == "release":
        # Do not wait inside the same release concurrency group.
        return
    for _ in range(110):
        time.sleep(12)
        result = api(f"actions/runs/{run}")
        if (result["head_sha"] != sha or result["head_branch"] != branch
                or result["event"] != "workflow_dispatch" or result["run_attempt"] != 1):
            raise ValueError("Review identity changed")
        if result["status"] == "completed" and result["conclusion"] == "success":
            with Path(env["GITHUB_OUTPUT"]).open("a") as out:
                print(f"run={run}", file=out)
            return
        if result["status"] not in ("queued", "in_progress", "pending", "requested"):
            raise ValueError("Review failed or requires intervention")
    raise TimeoutError("Review did not finish")


if __name__ == "__main__":
    dispatch(sys.argv[1])
