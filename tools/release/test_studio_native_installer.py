"""Portable rejection tests, never a claim of native installer execution."""
import json, tempfile, unittest
from pathlib import Path
from unittest import mock
import studio_native_installer as i

class NativeInstaller(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.archive=self.root/"preview.zip";self.archive.write_bytes(b"fixture")
        self.receipt=self.root/"preview.json"
        self.commit="a"*40
        self.record={"status":"native_smoke_passed","version":i.p.VERSION,"commit":self.commit,
                     "platform":"Windows-x64","archive_sha256":i.p.sha(self.archive),
                     "archive_bytes":self.archive.stat().st_size,
                     "compiler_sha256":{"dur":"a"*64,"dur-genesis":"b"*64}}
        self.receipt.write_text(json.dumps(self.record))
    def test_receipt_requires_same_commit_platform_and_bytes(self):
        self.assertEqual(i.verify_source(self.archive,self.receipt,self.commit,"Windows-x64"),["a"*64,"b"*64])
        for key,value in (("commit","b"*40),("platform","macOS-arm64"),("archive_bytes",12),("status","failed"),("compiler_sha256",{})):
            self.receipt.write_text(json.dumps(dict(self.record,**{key:value})))
            with self.assertRaises(ValueError):i.verify_source(self.archive,self.receipt,self.commit,"Windows-x64")
        self.receipt.write_text(json.dumps(self.record))
        self.archive.write_bytes(b"mutated")
        with self.assertRaises(ValueError):i.verify_source(self.archive,self.receipt,self.commit,"Windows-x64")
    def test_file_inventory_checks_all_bytes(self):
        folder=self.root/"payload";folder.mkdir()
        (folder/"a").write_bytes(b"alpha")
        one=i.payload_inventory(folder)
        (folder/"a").write_bytes(b"beta");self.assertNotEqual(one,i.payload_inventory(folder))
        with self.assertRaises(ValueError):i.payload_inventory(self.root/"missing")
    def test_no_published_installer_when_installed_app_fails(self):
        out=self.root/"out"
        def fake(work, stage, installed):
            file=work/"pending.exe";file.write_bytes(b"mock installer")
            return file
        with mock.patch.object(i.p.LEGACY,"check_host"),mock.patch.object(i.p.LEGACY,"normal_windows_extract"),mock.patch.object(i,"windows",side_effect=fake),mock.patch.object(i.p,"smoke_folder",side_effect=RuntimeError("actual installed app failed")):
            with self.assertRaisesRegex(RuntimeError,"actual installed app failed"):
                i.build("Windows-x64",self.archive,self.receipt,self.commit,out)
        self.assertEqual(list(out.iterdir()),[])
    def test_existing_installer_not_overwritten(self):
        out=self.root/"out";out.mkdir()
        target=out/f"DUR-Studio-Genesis-{i.p.VERSION}-Windows-x64.exe";target.write_bytes(b"keep")
        with mock.patch.object(i.p.LEGACY,"check_host"),mock.patch.object(i,"windows") as make:
            with self.assertRaisesRegex(ValueError,"exists"):
                i.build("Windows-x64",self.archive,self.receipt,self.commit,out)
            make.assert_not_called()
        self.assertEqual(target.read_bytes(),b"keep")
    def test_dmg_detaches_if_copy_fails(self):
        work=self.root
        def fail(argv,**kwargs):
            if argv[0]=="ditto":raise RuntimeError("copy failed")
        with mock.patch.object(i.p,"run",side_effect=fail) as run:
            with self.assertRaisesRegex(RuntimeError,"copy failed"):i.mac(work,work/"stage",work/"installed")
            self.assertEqual(run.call_args.args[0],["hdiutil","detach",work/"mounted"])
    def test_nsis_user_scope_and_no_replacement(self):
        self.assertIn("RequestExecutionLevel user",i.NSIS)
        self.assertIn("SetOverwrite off",i.NSIS)
        self.assertIn('IfFileExists "$INSTDIR\\." refuse',i.NSIS)

if __name__=="__main__":unittest.main()
