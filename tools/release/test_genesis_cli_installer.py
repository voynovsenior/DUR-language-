"""Portable rejection tests, not native installer execution evidence."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

import genesis_cli_installer as i

class CliInstaller(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.legacy=self.root/"dur";self.legacy.write_bytes(b"legacy")
        self.archive=self.root/"v.zip";self.archive.write_bytes(b"zip")
        self.checksum=self.root/"v.zip.sha256";self.checksum.write_text("test")
        self.commit="a"*40
        self.payload={"bin/dur-genesis.exe":b"genesis","examples/genesis/sample.dur":b"test"}
    def test_combined_manifest_contains_both_compilers_and_original_payload(self):
        stage=self.root/"stage"
        with mock.patch.object(i.p,"header"):
            expected=i.write_payload(stage,self.payload,self.legacy,"Windows-x64",self.commit,"b"*64)
        self.assertIn("bin/dur.exe",expected)
        self.assertIn("bin/dur-genesis.exe",expected)
        self.assertIn("INSTALLER-MANIFEST.json",expected)
        meta=json.loads((stage/"INSTALLER-MANIFEST.json").read_text())
        self.assertEqual(meta["archive_sha256"],"b"*64)
        self.assertEqual((stage/"bin/dur.exe").read_bytes(),b"legacy")
        self.assertEqual((stage/"bin/dur-genesis.exe").read_bytes(),b"genesis")
        self.assertEqual((stage/"examples/genesis/sample.dur").read_bytes(),b"test")
        self.assertEqual(meta["files"]["bin/dur.exe"],expected["bin/dur.exe"])
    def test_duplicate_legacy_and_archive_escape_refused(self):
        for ordinal,mutation in enumerate(({"bin/dur.exe":b"x"},{"../outside":b"x"})):
            with mock.patch.object(i.p,"header"),self.assertRaises(ValueError):
                i.write_payload(self.root/f"stage{ordinal}",dict(self.payload,**mutation),self.legacy,"Windows-x64",self.commit,"b"*64)
        self.assertFalse((self.root/"outside").exists())
    def test_zip_verifier_dispatch_and_mutation_refusal(self):
        with mock.patch.object(i.win_zip,"inspect",return_value=self.payload) as win:
            self.assertEqual(i.verified_zip(self.archive,self.checksum,self.commit,"Windows-x64")[0],self.payload)
            win.assert_called_once_with(self.archive,self.commit,self.checksum)
        def mutate(*args):
            self.archive.write_bytes(b"other")
            return self.payload
        with mock.patch.object(i.unix_zip,"inspect",side_effect=mutate),self.assertRaisesRegex(ValueError,"changed"):
            i.verified_zip(self.archive,self.checksum,self.commit,"macOS-arm64")
    def test_no_publish_if_actual_installed_cli_fails(self):
        out=self.root/"out"
        with mock.patch.object(i.p.LEGACY,"check_host"),mock.patch.object(i,"verified_zip",return_value=(self.payload,"b"*64)),mock.patch.object(i.p,"header"),mock.patch.object(i.native,"windows"),mock.patch.object(i,"installed_smoke",side_effect=RuntimeError("CLI failed")):
            with self.assertRaisesRegex(RuntimeError,"CLI failed"):
                i.build("Windows-x64",self.archive,self.checksum,self.legacy,self.commit,out)
        self.assertEqual(list(out.iterdir()),[])
    def test_installed_hash_mismatch_does_not_execute(self):
        stage=self.root/"stage"
        with mock.patch.object(i.p,"header"):
            expected=i.write_payload(stage,self.payload,self.legacy,"Windows-x64",self.commit,"b"*64)
        (stage/"bin/dur.exe").write_bytes(b"substituted")
        with mock.patch.object(i.p,"compiler_smoke") as smoke:
            with self.assertRaisesRegex(ValueError,"inventory mismatch"):
                i.installed_smoke(stage,"Windows-x64",expected,self.root)
            smoke.assert_not_called()
    def test_native_scope_separate_from_studio(self):
        self.assertIn('DUR Genesis CLI Preview 3.0.0-dev',i.CLI_NSIS)
        self.assertNotIn('DUR Studio Genesis Preview',i.CLI_NSIS)

if __name__=="__main__":unittest.main()
