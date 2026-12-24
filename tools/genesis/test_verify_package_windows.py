"""Rejection tests on any host; synthetic PE fixture is never executed."""
import json
from pathlib import Path
import struct
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import warnings
import zipfile

import verify_package_windows as v

COMMIT="a"*40


def pe_fixture():
    data=bytearray(1024)
    data[:2]=b"MZ"
    struct.pack_into("<I",data,0x3c,64)
    data[64:68]=b"PE\0\0"
    struct.pack_into("<HHIIIHH",data,68,0x8664,1,0,0,0,240,2)
    opt=88
    struct.pack_into("<H",data,opt,0x20b)
    struct.pack_into("<I",data,opt+16,4096)
    struct.pack_into("<II",data,opt+32,4096,512)
    struct.pack_into("<II",data,opt+56,8192,512)
    struct.pack_into("<H",data,opt+68,3)
    struct.pack_into("<I",data,opt+108,16)
    sec=328
    data[sec:sec+8]=b".text\0\0\0"
    struct.pack_into("<IIII",data,sec+8,512,4096,512,512)
    struct.pack_into("<I",data,sec+36,0x60000020)
    return bytes(data)


class WindowsBoundary(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.archive=self.root/"DUR-Genesis-3.0.0-dev-Windows-x64.zip"
        self.checksum=self.archive.with_suffix(".zip.sha256")
        self.data={}
        for name in sorted(v.PAYLOAD-{v.BIN}):
            self.data[name]=(v.HERE/name).read_bytes()
        self.data[v.BIN]=pe_fixture()

    def make(self,change=None,manifest_edit=None):
        manifest={"schema":"dur-genesis-package-v1","version":"3.0.0-dev","platform":"Windows-x64",
                  "commit":COMMIT,"files":{n:{"sha256":v.sha(b),"size":len(b)} for n,b in self.data.items()}}
        if manifest_edit: manifest_edit(manifest)
        files=list(self.data.items())+[("MANIFEST.json",json.dumps(manifest).encode())]
        with warnings.catch_warnings():
            warnings.simplefilter("ignore",UserWarning)
            with zipfile.ZipFile(self.archive,"w") as z:
                for name,data in files:
                    mode=0o100755 if name==v.BIN else 0o100644
                    if change: name,data,mode=change(name,data,mode)
                    info=zipfile.ZipInfo(name)
                    info.create_system=3
                    info.external_attr=mode<<16
                    z.writestr(info,data)
        self.checksum.write_text(f"{v.sha(self.archive.read_bytes())}  {self.archive.name}\n",newline="\n")

    def verify(self,commit=COMMIT):
        return v.inspect(self.archive,commit,self.checksum)

    def test_valid_structural_only(self):
        self.make()
        self.assertEqual(self.verify(),self.data)

    def test_builder_and_verifier_agree_without_running_fixture(self):
        import package_windows as pack
        self.assertEqual(set(pack.PAYLOAD)|{pack.BINARY_PATH},v.PAYLOAD)
        binary=self.root/"dur-genesis.exe"
        binary.write_bytes(self.data[v.BIN])
        # Only the builder's host and process status are mocked; the archive,
        # PE/manifest checks, checksum, and fixture-byte comparison are real.
        with patch.object(pack,"native_host",return_value="Windows-x64"), \
             patch.object(pack.subprocess,"run",return_value=subprocess.CompletedProcess([],0,pack.VERSION_STDOUT,b"")):
            archive,checksum=pack.build_package(binary,COMMIT,self.root/"built")
        self.assertEqual(v.inspect(archive,COMMIT,checksum),self.data)

    def test_invalid_pe(self):
        baseline=pe_fixture()
        for field,off,data in [
            ("DOS",0,b"NO"),("PE-offset",0x3c,b"\xff\xff\xff\xff"),
            ("PE-signature",64,b"XX"),("ARM64",68,b"\x64\xaa"),
            ("PE32",88,b"\x0b\x01"),("DLL",86,b"\x02\x20"),
            ("sections",70,b"\0\0"),("subsystem",88+68,b"\x02\0"),
            ("entry",88+16,b"\0\0\0\0"),("raw-size",328+16,b"\xff\xff\xff\xff"),
            ("no-exec",328+36,b"\x20\0\0\0")]:
            with self.subTest(field=field):
                altered=bytearray(baseline)
                altered[off:off+len(data)]=data
                self.data[v.BIN]=bytes(altered)
                self.make()
                with self.assertRaises(ValueError): self.verify()
        self.data[v.BIN]=baseline[:200]
        self.make()
        with self.assertRaises(ValueError): self.verify()

    def test_paths_permissions_and_duplicate(self):
        for path in ["../README.md","/README.md","C:/README.md","README.md:ads",
                     "docs\\README.md","./README.md","readme.md","README.md ","LICENSE"]:
            self.make(lambda n,b,m:(path,b,m) if n=="README.md" else (n,b,m))
            with self.subTest(path=path),self.assertRaises(ValueError): self.verify()
        for mode in [0o120777,0o040755,0o100777,0o100755]:
            self.make(lambda n,b,m:(n,b,mode) if n=="README.md" else (n,b,m))
            with self.subTest(mode=mode),self.assertRaises(ValueError): self.verify()

    def test_manifest(self):
        for field,val in [("platform","Linux-x64"),("schema","wrong"),("commit","b"*40),("version","stable")]:
            self.make(manifest_edit=lambda m:m.update({field:val}))
            with self.subTest(field=field),self.assertRaises(ValueError): self.verify()
        self.make(manifest_edit=lambda m:m["files"]["README.md"].update(size=True))
        with self.assertRaises(ValueError): self.verify()
        self.make(manifest_edit=lambda m:m["files"].pop("README.md"))
        with self.assertRaises(ValueError): self.verify()

    def test_bad_checksum_and_crc(self):
        self.make()
        self.checksum.write_bytes(b"0"*64+b"  "+self.archive.name.encode()+b"\n")
        with self.assertRaises(ValueError): self.verify()
        self.make()
        raw=bytearray(self.archive.read_bytes())
        with zipfile.ZipFile(self.archive) as z:
            local=z.getinfo("README.md").header_offset
        name_size,extra_size=struct.unpack_from("<HH",raw,local+26)
        raw[local+30+name_size+extra_size]^=1
        self.archive.write_bytes(raw)
        self.checksum.write_bytes(f"{v.sha(raw)}  {self.archive.name}\n".encode())
        with self.assertRaises(zipfile.BadZipFile): self.verify()

    def test_rehashed_forged_code_and_fixtures(self):
        for name in sorted(v.PAYLOAD-{v.BIN}):
            original=self.data[name]
            self.data[name]=original+b"\nforged"
            self.make()
            with self.subTest(name=name),self.assertRaisesRegex(ValueError,"trusted checkout"):
                self.verify()
            self.data[name]=original

    def test_non_native_host_refuses_before_execution(self):
        with patch.object(v,"host_matches",return_value=False),patch.object(v.subprocess,"run") as run:
            with self.assertRaisesRegex(ValueError,"native Windows"):
                v.smoke(self.data)
            run.assert_not_called()


if __name__=="__main__":
    unittest.main()
