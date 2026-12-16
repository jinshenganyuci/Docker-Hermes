"""Regenerate hash locks from the pinned image. Never import upstream or proposed code."""
import argparse
import difflib
import hashlib
from pathlib import Path
import re
import subprocess
import tempfile

FILES = ("hermes_cli/models.py", "hermes_cli/inventory.py", "agent/codex_service_tiers.py",
         "agent/transports/codex.py")
BASE = re.compile(r"docker.io/nousresearch/hermes-agent:v\d+\.\d+\.\d+-desktop@sha256:[a-f0-9]{64}")


def check(ok):
    if not ok:
        raise ValueError("Invalid source, diff or candidate")


def extract(desktop, root):
    check(BASE.fullmatch(desktop))
    subprocess.run(["docker","pull","-q",desktop], check=True)
    cid = subprocess.check_output(["docker","create","--network=none","--entrypoint=/bin/true",desktop],
                                  text=True).strip()
    check(re.fullmatch("[a-f0-9]{64}", cid))
    try:
        for name in FILES:
            dest = root / name
            dest.parent.mkdir(parents=True,exist_ok=True)
            check(not dest.exists() and not dest.is_symlink())
            subprocess.run(["docker","cp",cid+":/opt/hermes/"+name,str(dest)],check=True)
            check(dest.is_file() and not dest.is_symlink() and dest.stat().st_size <= 1024*1024)
    finally:
        subprocess.run(["docker","rm","-v",cid],check=True,stdout=subprocess.DEVNULL)


def hashes(path):
    return "".join(hashlib.sha256((path/n).read_bytes()).hexdigest()+"  "+n+"\n" for n in FILES)


def validate(src, patch, output):
    check(patch.is_file() and not patch.is_symlink() and 0 < patch.stat().st_size <= 65536)
    diff = patch.read_bytes().decode("utf-8")
    check(not re.search(r"[\x00-\x08\x0b-\x1f\x7f\u202a-\u202e\u2066-\u2069]", diff))
    lines = diff.splitlines()
    headers = [s[6:] for s in lines if s.startswith("--- a/")]
    check(headers and headers == [name for name in FILES if name in headers])
    check(headers == [s[6:] for s in lines if s.startswith("+++ b/")])
    check(all(s.startswith((" ", "+", "-", "@@ ")) for s in lines))
    for line in lines:
        if line.startswith("+") and not line.startswith("+++ "):
            check(not re.search(r"(?i)(://|__\w+__|\b(?:import|exec|eval|open|compile|subprocess|socket|os|requests|httpx|print|globals|builtins|shutil|sys|environ|pathlib|secrets|password|token|api_key)\b)",line))
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        for name in FILES:
            origin = src / name
            check(origin.resolve(strict=True)==src.resolve()/name and origin.is_file() and origin.stat().st_size<=1024*1024)
            dest = root / name
            dest.parent.mkdir(exist_ok=True,parents=True)
            dest.write_bytes(origin.read_bytes())
        before = hashes(root)
        # A fresh directory with no .git, no symlinks and exactly four input files.
        subprocess.run(["git","apply","--no-index","--whitespace=error","-"],cwd=root,
                       input=diff.encode(),check=True,stderr=subprocess.PIPE)
        canonical = "".join("".join(difflib.unified_diff((src/n).read_text().splitlines(True),
                              (root/n).read_text().splitlines(True),"a/"+n,"b/"+n)) for n in FILES)
        check(canonical==diff)
        output.mkdir(exist_ok=True,parents=True)
        (output/"tiers.patch").write_text(diff)
        (output/"before.sha256").write_text(before)
        (output/"after.sha256").write_text(hashes(root))


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--desktop",required=True)
    p.add_argument("--source",required=True,type=Path)
    p.add_argument("--patch",type=Path)
    p.add_argument("--output",type=Path)
    args=p.parse_args()
    extract(args.desktop,args.source)
    if args.patch:
        validate(args.source,args.patch,args.output)
