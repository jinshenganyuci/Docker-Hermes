"""Promote the single verified Linux AMD64 manifest without wrapping it in an index."""
import json
import os
import re
import subprocess

if __package__:
    from .resolve import call, published_entries, verify_images
else:
    from resolve import call, published_entries, verify_images


def main():
    image = os.environ["IMAGE"]
    version = os.environ["TAG"]
    sha = os.environ["GITHUB_SHA"]
    base = os.environ["DIGEST"]
    repo = os.environ["GITHUB_REPOSITORY"]
    if image != "ghcr.io/"+repo.lower() or not re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+-full-r3",version):
        raise ValueError("Unexpected target")
    if json.loads(call("gh","api","repos/"+repo+"/git/ref/heads/main"))["object"]["sha"] != sha:
        raise SystemExit("Not the current main commit")
    prefix = ["docker", "buildx", "imagetools"]
    staged = image + ":ci-" + os.environ["RUN_KEY"] + "-amd64"
    raw = call(*prefix, "inspect", "--raw", staged)
    entries = published_entries(raw)
    verify_images(image, entries, version, sha, base)
    digest = entries["amd64"]
    source = image + "@" + digest
    create = prefix + ["create", "--prefer-index=false"]
    preview = call(*create, "--dry-run", source)
    if json.loads(preview) != json.loads(raw):
        raise ValueError("Manifest preview mismatch")
    tags = [version, "sha-" + sha[:12], "latest"]
    for tag in tags:
        create += ["-t", image + ":" + tag]
    subprocess.run([*create, source], check=True)
    for tag in tags:
        ref = image + ":" + tag
        if call(*prefix, "inspect", "--raw", ref) != raw:
            raise ValueError("Published manifest differs from the tested image: " + ref)
        print(ref, "linux/amd64", digest)


if __name__=="__main__":
    main()
