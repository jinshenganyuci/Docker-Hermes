"""Fetch just three regular-file blobs from the exact pull request commit."""

import base64
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import ssl
import sys

SHA = re.compile(r"[a-f0-9]{40}")
REPOSITORY = re.compile(r"[a-zA-Z0-9-]{1,39}/[a-zA-Z0-9_.-]{1,100}")
FILES = {"tiers.patch": 65536, "before.sha256": 4096, "after.sha256": 4096}
RESPONSE_LIMIT = 4 * 1024 * 1024


def require(condition):
    if not condition:
        raise ValueError("Unexpected pull request patch data")


def get(repo, key, endpoint):
    require(REPOSITORY.fullmatch(repo) and repo.split("/", 1)[1] not in {".", ".."})
    require(re.fullmatch(r"git/(?:commits|trees|blobs)/[a-f0-9]{40}", endpoint))
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "Docker-Hermes-Patch-Review",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if key is not None:
        require(key and not re.search(r"[\x00-\x20\x7f]", key))
        headers["Authorization"] = "Bearer " + key
    conn = http.client.HTTPSConnection("api.github.com", timeout=20, context=ssl.create_default_context())
    try:
        conn.request("GET", "/repos/" + repo + "/" + endpoint, headers=headers)
        response = conn.getresponse()
        require(response.status == 200)
        raw = response.read(RESPONSE_LIMIT + 1)
        require(0 < len(raw) <= RESPONSE_LIMIT)
        return json.loads(raw)
    finally:
        conn.close()


def tree(fetch, sha):
    require(isinstance(sha, str) and SHA.fullmatch(sha))
    data = fetch("git/trees/" + sha)
    require(data["sha"] == sha and data.get("truncated") is False and isinstance(data["tree"], list))
    return data["tree"]


def entry(entries, name, mode, kind):
    found = [row for row in entries if row.get("path") == name]
    require(len(found) == 1)
    row = found[0]
    require(row.get("mode") == mode and row.get("type") == kind
            and isinstance(row.get("sha"), str) and SHA.fullmatch(row["sha"]))
    return row


def read_patch(fetch, head):
    require(isinstance(head, str) and SHA.fullmatch(head))
    commit = fetch("git/commits/" + head)
    require(commit["sha"] == head)
    root = tree(fetch, commit["tree"]["sha"])
    image = tree(fetch, entry(root, "image", "040000", "tree")["sha"])
    result = {}
    for name, limit in FILES.items():
        row = entry(image, name, "100644", "blob")
        size, sha = row["size"], row["sha"]
        require(type(size) is int and 0 < size <= limit)
        blob = fetch("git/blobs/" + sha)
        require(blob["sha"] == sha and type(blob["size"]) is int and blob["size"] == size
                and blob["encoding"] == "base64" and isinstance(blob["content"], str))
        data = base64.b64decode(blob["content"].replace("\n", ""), validate=True)
        require(len(data) == size and b"\0" not in data and data.endswith(b"\n"))
        require(hashlib.sha1(f"blob {size}\0".encode("ascii") + data).hexdigest() == sha)
        data.decode("utf-8", errors="strict")
        result[name] = data
    return result


def main():
    require(os.environ["GITHUB_EVENT_NAME"] == "pull_request_target")
    event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_bytes())
    pr = event["pull_request"]
    require(pr["base"]["ref"] == "main" and pr["base"]["repo"]["full_name"].lower()
            == os.environ["GITHUB_REPOSITORY"].lower())
    require(SHA.fullmatch(pr["base"]["sha"]))
    repo = pr["head"]["repo"]["full_name"]
    # The repository-scoped installation token does not need access to a public fork.
    key = os.environ["GH_TOKEN"] if repo.lower() == os.environ["GITHUB_REPOSITORY"].lower() else None
    data = read_patch(lambda endpoint: get(repo, key, endpoint), pr["head"]["sha"])
    output = Path(os.environ["RUNNER_TEMP"]).resolve(strict=True) / "pr-patch"
    output.mkdir(mode=0o700)
    for name, content in data.items():
        with (output / name).open("xb") as fp:
            fp.write(content)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        sys.exit("Cannot read and verify the three regular patch files at the pull request head.")
