import difflib
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from ci import candidate, propose, resolve, bundle

class PolicyTests(unittest.TestCase):
    def test_versions(self):
        self.assertEqual(resolve.stable({"tag_name":"v99.42.7"}),"v99.42.7")
        for release in ({"tag_name":"v2.0.0","prerelease":True},{"tag_name":"v1.0.5","draft":True},
                        {"tag_name":"v1.2.3\nkey=evil"},{"tag_name":"v1.0.5-rc1"}):
            with self.assertRaises(ValueError):
                resolve.stable(release)

    def test_platforms(self):
        items = [{"platform":{"os":"linux","architecture":arch},"digest":"sha256:"+c*64}
                 for arch,c in [("amd64","a"),("arm64","b")]]
        for valid in (items, items[:1]):
            resolve.require_amd64({"manifests": valid})
        for wrong in (items[1:], items+[items[0]], [dict(items[0], digest="unknown")]):
            with self.assertRaises(ValueError):
                resolve.require_amd64({"manifests":wrong})

    @patch.dict(os.environ, {"GITHUB_EVENT_NAME":"schedule","GITHUB_SHA":"test","GITHUB_REPOSITORY":"owner/example"})
    def test_schedule(self):
        raw=json.dumps({"manifests":[{"platform":{"os":"linux","architecture":a},"digest":"sha256:"+c*64}
                         for a,c in [("amd64","a"),("arm64","b")]]}).encode()
        digest="sha256:"+resolve.hashlib.sha256(raw).hexdigest()
        def child(arch, rev="test", wechat="builtin-v1"):
            return json.dumps({"os":"linux","architecture":arch,"config":{"Labels":{
                "org.opencontainers.image.base.digest":digest, "org.opencontainers.image.revision":rev,
                "org.opencontainers.image.version":"v99.42.7-full-r3","local.hermes.tiers":"all-v3",
                "local.hermes.wechat-native":wechat}}}).encode()
        pr={"head":{"repo":{"full_name":"Owner/Example"},"ref":"repair/v99.42.7-"+digest[7:23]+"-314-2"}}
        single = b'{"layers":[{}]}'
        for config,prs,want in ((child("amd64"),None,"false"),(child("amd64","old"),[],"true"),
                                (child("amd64",wechat=""),[],"true"),
                                (child("wrong"),[],"true"),(child("amd64","old"),[pr],"false")):
            with TemporaryDirectory() as tmp:
                f=Path(tmp)/"result"
                with patch.dict(os.environ, {"GITHUB_OUTPUT":str(f)}), patch.object(resolve,"call",
                    side_effect=[b'{"tag_name":"v99.42.7"}',raw,single,single,config,json.dumps(prs).encode()]),patch("builtins.print",wraps=print):
                    resolve.main()
                self.assertIn("build="+want, f.read_text().splitlines())

    def test_repair_retry(self):
        def item(repo, suffix):
            return {"head":{"repo":{"full_name":repo},"ref":"repair/key"+suffix}}
        def query(path):
            return [item("unknown/fork","")]*100 if path.endswith("page=1") else [item("owner/example","-100-2")]
        self.assertTrue(resolve.pending_repair(query, "Owner/Example", "key"))
        self.assertFalse(resolve.pending_repair(lambda _: [item("a/fork",""),item("owner/example","-abc")],
                                                "owner/example","key"))

    def test_candidate_limits(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            for name in candidate.FILES:
                p=root/name
                p.parent.mkdir(exist_ok=True,parents=True)
                p.write_text("enabled = False\n")
            diff=root/"change"
            def change(name,after):
                diff.write_text("".join(difflib.unified_diff(["enabled = False\n"],[after+"\n"],"a/"+name,"b/"+name)))
                candidate.validate(root,diff,root/"out")
            for name,after in [(".github/workflows/desktop.yml","enabled = True"),("../bad","enabled = True"),
                               ("image/test_tiers.py","skip = True"),(candidate.FILES[0],"import os")]:
                with self.assertRaises(ValueError):
                    change(name,after)
            change(candidate.FILES[0],"enabled = True")
            self.assertEqual({p.name for p in (root/"out").iterdir()},{"tiers.patch","before.sha256","after.sha256"})
            self.assertEqual((root/candidate.FILES[0]).read_text(),"enabled = False\n")

    def test_draft_only(self):
        with TemporaryDirectory() as tmp,patch.dict(os.environ, {"GITHUB_REF":"refs/heads/main","GITHUB_SHA":"abc",
            "GITHUB_SERVER_URL":"https://github.com","GITHUB_REPOSITORY":"owner/example","GITHUB_RUN_ID":"123",
            "GITHUB_REPOSITORY_OWNER":"owner","DESKTOP":"test","REPAIR_KEY":"v99.42.7-"+"a"*16}):
            cwd=os.getcwd()
            try:
                os.chdir(tmp)
                for d in ("candidate","image"):
                    Path(d).mkdir()
                    for f in ("tiers.patch","after.sha256","before.sha256"):
                        Path(d,f).write_text(d)
                os.environ.update(EXPECTED=bundle.fingerprint(Path("candidate")),GITHUB_OUTPUT=str(Path(tmp)/"out"))
                with patch.object(propose,"api",side_effect=[{"object":{"sha":"abc"}},[],{"tree":{"sha":"tree"}},
                      {"sha":"a"*40},{"sha":"c"*40},[],{},{"number":42}]) as api:
                    propose.main()
                writes = [(c.args[0],c.args[1]) for c in api.call_args_list if len(c.args)==2]
                self.assertEqual([t for t,_ in writes],["git/trees","git/commits","git/refs","pulls"])
                self.assertTrue(writes[2][1]["ref"].startswith("refs/heads/repair/"))
                self.assertTrue(writes[3][1]["draft"])
                self.assertEqual(writes[3][1]["base"],"main")
            finally:
                os.chdir(cwd)
