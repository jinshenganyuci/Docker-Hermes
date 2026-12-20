"""Bind the two tested variants, AI verdict, PR and release to identical bytes."""
import hashlib
import os
from pathlib import Path
import sys

FILES = ("tiers.patch", "before.sha256", "after.sha256")


def fingerprint(directory):
    if (directory.is_symlink() or not directory.is_dir() or
            {p.name for p in directory.iterdir()} != set(FILES)):
        raise ValueError("Expected exactly the three patch files")
    h = hashlib.sha256()
    for name in FILES:
        path = directory / name
        limit = 65536 if name == "tiers.patch" else 4096
        if path.is_symlink() or not path.is_file() or not 0 < path.stat().st_size <= limit:
            raise ValueError("Unexpected patch artifact")
        data = path.read_bytes()
        data.decode("utf-8")
        h.update(name.encode() + b"\0" + len(data).to_bytes(4, "big") + data)
    return h.hexdigest()


def verify():
    candidate = Path("candidate")
    digest = fingerprint(candidate)
    if digest != fingerprint(Path("comparison")):
        raise ValueError("Candidate mismatch between native runners")
    changed = any((candidate / name).read_bytes() != (Path("image") / name).read_bytes() for name in FILES)
    repair = os.environ["REPAIR"]
    if repair not in ("true", "false"):
        raise ValueError("Unknown probe outcome")
    if os.environ["MODE"] != "repair-drill" and changed != (repair == "true"):
        raise ValueError("Unexpected candidate changes")
    return digest


if __name__ == "__main__":
    value = verify()
    if sys.argv[1:] == ["--emit"]:
        with Path(os.environ["GITHUB_OUTPUT"]).open("a") as out:
            print("digest=" + value, file=out)
    elif sys.argv[1:] or value != os.environ["EXPECTED"]:
        sys.exit("Tested candidate changed")
