"""Resolve one stable desktop manifest for all jobs. No mutable tag is used for builds."""
import hashlib
import json
import os
import re
import subprocess
from pathlib import Path


def call(*args):
    return subprocess.check_output(args, timeout=120)


def targets(index):
    entries = {}
    for item in index["manifests"]:
        p = item.get("platform", {})
        arch = p.get("architecture")
        if p.get("os") == "linux" and arch in ("amd64", "arm64"):
            if arch in entries or not re.fullmatch(r"sha256:[a-f0-9]{64}", item["digest"]):
                raise ValueError("Ambiguous platform")
            entries[arch] = item["digest"]
    if set(entries) != {"amd64", "arm64"}:
        raise ValueError("Both Linux architectures are required")
    return entries


def verify_images(image, entries, version, sha, base):
    # docker save/load may produce a Docker v2 list without OCI index annotations.
    # The labels are part of each immutable child image config on both formats.
    for arch, child in entries.items():
        raw = call("docker", "buildx", "imagetools", "inspect", "--format",
                   "{{json .Image}}", image+"@"+child)
        config = json.loads(raw)
        if config["os"] != "linux" or config["architecture"] != arch:
            raise ValueError("Platform mismatch")
        expected = {"org.opencontainers.image.revision": sha,
                    "org.opencontainers.image.version": version,
                    "org.opencontainers.image.base.digest": base,
                    "local.hermes.tiers": "all-v3"}
        if not expected.items() <= config["config"]["Labels"].items():
            raise ValueError("Image provenance mismatch")


def stable(j):
    if j.get("draft") or j.get("prerelease") or not re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+", j["tag_name"]):
        raise ValueError("Expected a stable vX.Y.Z release")
    return j["tag_name"]


def main():
    version = stable(json.loads(call("gh", "api", "repos/NousResearch/hermes-agent/releases/latest")))
    desktop = "docker.io/nousresearch/hermes-agent:" + version + "-desktop"
    raw = call("docker", "buildx", "imagetools", "inspect", "--raw", desktop)
    digest = "sha256:" + hashlib.sha256(raw).hexdigest()
    targets(json.loads(raw))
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
            top = json.loads(manifests[0])
            if manifests[0] == manifests[1]:
                verify_images(image, targets(top), tag, os.environ["GITHUB_SHA"], digest)
                build = False
        except (subprocess.SubprocessError, KeyError, ValueError):
            pass
        if build:
            existing = json.loads(call("gh","api","repos/"+repo+"/pulls?state=open&head="+repo.split("/")[0]+":repair/"+key))
            if existing:
                print("An open repair PR already tracks this exact desktop digest.")
                build = False
    values = dict(version=version, desktop=desktop+"@"+digest, digest=digest, image=image,
                  tag=tag, key=key, build=str(build).lower())
    for k,v in values.items():
        print(k+"="+v)
    if os.environ.get("GITHUB_OUTPUT"):
        with Path(os.environ["GITHUB_OUTPUT"]).open("a") as f:
            for k,v in values.items():
                print(k+"="+v,file=f)


if __name__=="__main__":
    main()
