"""Only promote the two exact, immutable native images that passed tests."""
import hashlib
import json
import os
import re
import subprocess

from resolve import targets, call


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
    prefix = ["docker","buildx","imagetools"]
    items = {}
    for arch in ("amd64","arm64"):
        raw = call(*prefix, "inspect","--raw",image+":ci-"+os.environ["RUN_KEY"]+"-"+arch)
        if "layers" not in json.loads(raw):
            raise ValueError("Expected single platform image")
        items[arch]="sha256:"+hashlib.sha256(raw).hexdigest()
    labels={"org.opencontainers.image.source":"https://github.com/"+repo,
            "org.opencontainers.image.revision":sha, "org.opencontainers.image.base.digest":base,
            "org.opencontainers.image.version":version}
    cmd = prefix+["create"]
    for k,v in labels.items():
        cmd += ["--annotation","index:"+k+"="+v]
    tags = [version, "sha-"+sha[:12], "latest"]
    for tag in tags:
        cmd += ["-t",image+":"+tag]
    subprocess.run(cmd+[image+"@"+i for i in items.values()],check=True)
    indices=[]
    for tag in tags:
        raw = call(*prefix,"inspect","--raw",image+":"+tag)
        index = json.loads(raw)
        if targets(index)!=items or not labels.items() <= index.get("annotations",{}).items():
            raise ValueError("Published index mismatch")
        indices.append(hashlib.sha256(raw).hexdigest())
        print(image+":"+tag, "linux/amd64 linux/arm64", "sha256:"+indices[-1])
    if len(set(indices))!=1:
        raise ValueError("Inconsistent tag digests")


if __name__=="__main__":
    main()
