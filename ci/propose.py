"""Create one review branch from the tested files. No merge, approval or release path."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys

if __package__:
    from .resolve import pending_repair
    from .bundle import fingerprint
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from resolve import pending_repair
    from bundle import fingerprint


def api(path, body=None):
    args = ["gh", "api", "repos/" + os.environ["GITHUB_REPOSITORY"] + "/" + path]
    if body is not None:
        args += ["-X", "POST", "--input", "-"]
    return json.loads(subprocess.check_output(args, input=json.dumps(body).encode() if body else None))


def main():
    if fingerprint(Path("candidate")) != os.environ["EXPECTED"]:
        raise SystemExit("Candidate mismatch")
    key = os.environ["REPAIR_KEY"]
    if not re.fullmatch(r"v\d+\.\d+\.\d+-[a-f0-9]{16}",key):
        raise SystemExit("Unexpected repair key")
    sha = os.environ["GITHUB_SHA"]
    if os.environ["GITHUB_REF"] != "refs/heads/main" or api("git/ref/heads/main")["object"]["sha"] != sha:
        raise SystemExit("Main changed. Run a fresh check.")
    head = "repair/" + key
    if pending_repair(api, os.environ["GITHUB_REPOSITORY"], key):
        raise SystemExit("A repair PR is already open.")
    original = api("git/commits/" + sha)["tree"]["sha"]
    entries = []
    for name in ("tiers.patch","after.sha256","before.sha256"):
        f = Path("candidate")/name
        if f.is_symlink() or not f.is_file() or not 0 < f.stat().st_size <= 65536:
            raise SystemExit("Invalid patch artifact")
        content = f.read_bytes()
        if content == (Path("image")/name).read_bytes():
            continue
        entries.append({"path":"image/"+name,"type":"blob","mode":"100644","content":content.decode("utf-8")})
    if not entries:
        raise SystemExit("The candidate has no changes.")
    tree = api("git/trees",{"base_tree":original,"tree":entries})["sha"]
    title = "Review desktop speed compatibility for " + key
    commit = api("git/commits",{"message":title,"tree":tree,"parents":[sha]})["sha"]
    # Never update a pre-existing ref, even a branch with the same name.
    if api("git/matching-refs/heads/" + head):
        head += "-" + os.environ["GITHUB_RUN_ID"] + "-" + os.environ["GITHUB_RUN_ATTEMPT"]
    api("git/refs",{"ref":"refs/heads/"+head,"sha":commit})
    url = os.environ["GITHUB_SERVER_URL"]+"/"+os.environ["GITHUB_REPOSITORY"]+"/actions/runs/"+os.environ["GITHUB_RUN_ID"]
    pr = api("pulls", {"title":title,"head":head,"base":"main","draft":True,
          "body":"AI-assisted compatibility candidate. The offline checks passed on two independent Linux AMD64 runners. "
                 "Automatic merge requires independent AI approval and all checks on these exact files.\n\n"
                 "Official image: `"+os.environ["DESKTOP"]+"`\n\n[Validation run]("+url+")"})
    if not (type(pr["number"]) is int and pr["number"] > 0 and re.fullmatch(r"[a-f0-9]{40}", commit)
            and re.fullmatch(r"[a-f0-9]{40}", tree)):
        raise SystemExit("Unexpected GitHub response")
    with Path(os.environ["GITHUB_OUTPUT"]).open("a") as out:
        for field, value in dict(number=pr["number"], head=commit, tree=tree, branch=head).items():
            print(f"{field}={value}", file=out)
    print("Opened draft PR", pr["number"])


if __name__=="__main__":
    main()
