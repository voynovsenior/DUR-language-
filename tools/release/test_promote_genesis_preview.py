"""Synthetic fixture-only controls. No network, publishing, or credentials."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock
import zipfile

import promote_genesis_preview as p

def plan():
    return {"phase":54,"target_sha":"a"*40,"gates":{k:i for i,k in enumerate(sorted(p.required_workflows(54)),1)},
            "artifacts":{k:i for i,k in enumerate(sorted(p.artifact_specs()),100)}}

class Promotion(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);self.plan=plan()
    def test_exact_plan_and_required_gate_ids(self):
        self.assertEqual(p.validate_plan(self.plan),self.plan)
        for k,v in (("phase",49),("target_sha","bad"),("gates",{}),("artifacts",{})):
            with self.assertRaises(ValueError):p.validate_plan(dict(self.plan,**{k:v}))
    def test_refuse_wrong_ci_commit_branch_and_skipped_job(self):
        key="frontend.yml"
        meta={"id":self.plan["gates"][key],"head_sha":self.plan["target_sha"],"head_branch":"dev/dur-3.0-genesis-phase54",
              "path":".github/workflows/frontend.yml","status":"completed","conclusion":"success","repository":{"full_name":p.REPO}}
        p.validate_run(meta,self.plan,key)
        for delta in [{"head_sha":"b"*40},{"head_branch":"dev/dur-3.0-genesis-phase53"},{"conclusion":"failure"},{"path":".github/workflows/other.yml"}]:
            with self.assertRaises(ValueError):p.validate_run(dict(meta,**delta),self.plan,key)
        p.validate_jobs({"total_count":1,"jobs":[{"status":"completed","conclusion":"success"}]})
        for j in ({"total_count":1,"jobs":[{"status":"completed","conclusion":"skipped"}]},{"total_count":2,"jobs":[{"status":"completed","conclusion":"success"}]}):
            with self.assertRaises(ValueError):p.validate_jobs(j)
    def test_artifact_exact_lineage_and_digest(self):
        name="genesis-studio-installer-preview-macOS-arm64"
        meta={"id":self.plan["artifacts"][name],"name":name,"expired":False,"size_in_bytes":42,"digest":"sha256:"+"b"*64,
              "workflow_run":{"id":self.plan["gates"]["genesis-studio-preview.yml"],"head_sha":"a"*40,"head_branch":"dev/dur-3.0-genesis-phase54"}}
        self.assertEqual(p.validate_artifact(meta,self.plan,name),"b"*64)
        for delta in ({"expired":True},{"digest":None},{"id":1},{"workflow_run":{}}):
            with self.assertRaises(ValueError):p.validate_artifact(dict(meta,**delta),self.plan,name)
    def test_outer_extract_exact_files_and_path_escape(self):
        expected=p.expected_names("Windows-x64","studio-installer")
        archive=self.root/"outer.zip";out=self.root/"out";out.mkdir()
        with zipfile.ZipFile(archive,"w") as z:
            for name in expected:z.writestr(name,b"fixture")
        p.extract_outer(archive,out,"Windows-x64","studio-installer")
        self.assertEqual(set(x.name for x in out.iterdir()),expected)
        bad=self.root/"bad.zip";other=self.root/"other";other.mkdir()
        with zipfile.ZipFile(bad,"w") as z:z.writestr("../escape.exe",b"bad")
        with self.assertRaises(ValueError):p.extract_outer(bad,other,"Windows-x64","studio-installer")
        self.assertFalse((self.root/"escape.exe").exists())
    def test_inner_checksums_lf_crlf_and_mismatch(self):
        binary=self.root/"fixture.exe";binary.write_bytes(b"fixture")
        side=self.root/"fixture.exe.sha256";d=p.sha(binary)
        for ending in ("\n","\r\n"):
            side.write_bytes(f"{d}  fixture.exe{ending}".encode())
            self.assertEqual(p.check_checksum(binary,side),d)
        binary.write_bytes(b"bad")
        with self.assertRaises(ValueError):p.check_checksum(binary,side)
    def test_receipt_target_and_native_status_required(self):
        f=self.root/"receipt.json"
        r={"commit":"a"*40,"platform":"Windows-x64","version":p.VERSION,"status":"native_installed_cli_smoke_passed",
           "compiler_sha256":{"dur":"a"*64,"dur-genesis":"b"*64}}
        f.write_text(json.dumps(r))
        self.assertEqual(p.receipt_base(f,self.plan,"Windows-x64",r["status"]),r)
        for delta in ({"status":"native_smoke_passed"},{"commit":"b"*40},{"platform":"macOS-arm64"}):
            f.write_text(json.dumps(dict(r,**delta)))
            with self.assertRaises(ValueError):p.receipt_base(f,self.plan,"Windows-x64",r["status"])
    def test_historical_zip_exact_manifest(self):
        path=self.root/"cli.zip";raw=b"binary";digest=hashlib.sha256(raw).hexdigest()
        manifest={"schema":"dur-genesis-package-v1","version":p.VERSION,"commit":"a"*40,
                  "platform":"Windows-x64","files":{"bin/dur-genesis.exe":{"size":len(raw),"sha256":digest}}}
        def make(blob):
            with zipfile.ZipFile(path,"w") as z:
                for name,data in (("bin/dur-genesis.exe",blob),("MANIFEST.json",json.dumps(manifest).encode())):
                    info=zipfile.ZipInfo(name);info.create_system=3;info.external_attr=0o100644<<16;z.writestr(info,data)
        make(raw);p.check_cli_zip(path,self.plan,"Windows-x64",digest)
        make(b"tamper")
        with self.assertRaises(ValueError):p.check_cli_zip(path,self.plan,"Windows-x64",digest)
    def test_existing_tag_blocks_draft(self):
        api=mock.Mock();api.api.return_value={"object":{"sha":"a"*40}}
        with self.assertRaisesRegex(ValueError,"already exists"):p.publish(api,self.plan,[])
        self.assertEqual(api.api.call_count,1);api.upload.assert_not_called()
    def test_existing_unlisted_draft_blocks_promotion(self):
        api=mock.Mock();api.api.side_effect=[None,None,[{"tag_name":p.tag_for(self.plan),"draft":True}]]
        with self.assertRaisesRegex(ValueError,"draft already exists"):p.publish(api,self.plan,[])
        api.upload.assert_not_called()
    def test_upload_digest_mismatch_blocks_publish_after_draft(self):
        api=mock.Mock();tag=p.tag_for(self.plan)
        receipt={"id":7,"draft":True,"prerelease":True,"tag_name":tag,"target_commitish":"a"*40}
        f=self.root/"file";f.write_bytes(b"asset")
        api.api.side_effect=[None,None,[],receipt,[{"name":"file","state":"uploaded","size":5,"digest":"sha256:"+"0"*64}]]
        with self.assertRaisesRegex(ValueError,"differs"):p.publish(api,self.plan,[f])
        self.assertFalse(any(c.kwargs.get("method")=="PATCH" or (len(c.args)>1 and c.args[1]=="PATCH") for c in api.api.call_args_list))
    def test_release_asset_inventory_and_context_guard(self):
        f=self.root/"valid";f.write_bytes(b"asset")
        p.validate_assets([{"name":"valid","state":"uploaded","size":5,"digest":"sha256:"+p.sha(f)}],[f])
        with mock.patch.dict("os.environ",{},clear=True),self.assertRaises(ValueError):p.main()

if __name__=="__main__":unittest.main()
