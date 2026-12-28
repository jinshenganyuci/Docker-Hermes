"""Resolve one stable desktop manifest for all jobs. No mutable tag is used for builds."""
import hashlib
import json
import os
import re
import subprocess
from pathlib import Path


def call(*args):
    return subprocess.check_output(args, timeout=120)


def require_amd64(index):
    """The official Desktop index may also contain unrelated platforms."""
    matches = [item["digest"] for item in index["manifests"]
               if item.get("platform", {}).get("os") == "linux"
               and item["platform"].get("architecture") == "amd64"]
    if len(matches) != 1 or not re.fullmatch(r"sha256:[a-f0-9]{64}", matches[0]):
        raise ValueError("Expected a unique Linux AMD64 image")


def verify_images(image, entries, version, sha, base):
    if set(entries) != {"amd64"}:
        raise ValueError("Only linux/amd64 may be published")
    for arch, child in entries.items():
        raw = call("docker", "buildx", "imagetools", "inspect", "--format",
                   "{{json .Image}}", image+"@"+child)
        config = json.loads(raw)
        if config["os"] != "linux" or config["architecture"] != arch:
            raise ValueError("Platform mismatch")
        expected = {"org.opencontainers.image.revision": sha,
                    "org.opencontainers.image.version": version,
                    "org.opencontainers.image.base.digest": base,
                    "local.hermes.tiers": "all-v3",
                    "local.hermes.wechat-native": "builtin-v1"}
        if not expected.items() <= config["config"]["Labels"].items():
            raise ValueError("Image provenance mismatch")


def pending_repair(query, repo, key):
    # Include retries created when a previous review branch is still present.
    pattern = re.compile(r"repair/" + re.escape(key) + r"(?:-[0-9]+-[0-9]+)?")
    page = 1
    while True:
        rows = query(f"pulls?state=open&base=main&per_page=100&page={page}")
        for pr in rows:
            head = pr["head"]
            if (head.get("repo") or {}).get("full_name", "").lower() == repo.lower() and pattern.fullmatch(head["ref"]):
                return True
        if len(rows) < 100:
            return False
        page += 1


def stable(j):
    if j.get("draft") or j.get("prerelease") or not re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+", j["tag_name"]):
        raise ValueError("Expected a stable vX.Y.Z release")
    return j["tag_name"]


def debian_release(marker, digest, event):
    """Limit the external handoff to the marked commit and its tested base.

    This never selects a base. The latest stable release is resolved first.
    A later scheduled upstream update follows the normal release workflow.
    """
    if not marker:
        return False
    if not re.fullmatch(r'sha256:[a-f0-9]{64}', marker):
        raise ValueError('Invalid Debian-AMD64 trailer')
    if marker != digest and event != 'schedule':
        raise SystemExit('The upstream Desktop changed. Revalidate before handoff.')
    return marker == digest


def published_entries(raw):
    """GHCR holds one native manifest. verify_images checks its platform and labels."""
    doc = json.loads(raw)
    if not isinstance(doc, dict) or not isinstance(doc.get("layers"), list) or not doc["layers"] or "manifests" in doc:
        raise ValueError("Expected one platform manifest")
    return {"amd64": "sha256:" + hashlib.sha256(raw).hexdigest()}


def main():
    version = stable(json.loads(call("gh", "api", "repos/NousResearch/hermes-agent/releases/latest")))
    desktop = "docker.io/nousresearch/hermes-agent:" + version + "-desktop"
    raw = call("docker", "buildx", "imagetools", "inspect", "--raw", desktop)
    digest = "sha256:" + hashlib.sha256(raw).hexdigest()
    require_amd64(json.loads(raw))
    debian = debian_release(os.environ.get('DEBIAN_AMD64', ''), digest, os.environ.get('GITHUB_EVENT_NAME'))
    expected = os.environ.get("EXPECTED_SHA", ""), os.environ.get("EXPECTED_DESKTOP", "")
    if any(expected) and expected != (os.environ["GITHUB_SHA"], desktop+"@"+digest):
        raise SystemExit("Dispatch target or upstream changed. Start a fresh run.")
    repo = os.environ["GITHUB_REPOSITORY"].lower()
    if not re.fullmatch(r"[a-z0-9-]+/[a-z0-9_.-]+", repo):
        raise ValueError("Unexpected repository")
    image = "ghcr.io/" + repo
    tag = version + "-full-r3"
    key = version + "-" + digest[7:23]
    build = True
    if os.environ.get("GITHUB_EVENT_NAME") == "schedule":
        # Both published tags must still identify the same tested release and commit.
        try:
            manifests = [call("docker","buildx","imagetools","inspect","--raw",image+":"+t) for t in ("latest", tag)]
            if manifests[0] == manifests[1]:
                entries = published_entries(manifests[0])
                verify_images(image, entries, tag, os.environ["GITHUB_SHA"], digest)
                build = False
        except (subprocess.SubprocessError, KeyError, ValueError):
            pass
        if build:
            def query(path):
                return json.loads(call("gh", "api", "repos/"+repo+"/"+path))
            if pending_repair(query, repo, key):
                print("An open repair PR already tracks this exact desktop digest.")
                build = False
    values = dict(version=version, desktop=desktop+"@"+digest, digest=digest, image=image,
                  tag=tag, key=key, build=str(build).lower(), debian_amd64=str(debian).lower())
    for k,v in values.items():
        print(k+"="+v)
    if os.environ.get("GITHUB_OUTPUT"):
        with Path(os.environ["GITHUB_OUTPUT"]).open("a") as f:
            for k,v in values.items():
                print(k+"="+v,file=f)


if __name__=="__main__":
    main()
