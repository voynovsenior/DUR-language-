"""Host-independent malformed-package tests. No fixture executable is run."""
import json
from pathlib import Path
import struct
import tempfile
import unittest
import warnings
import zipfile

import verify_package as v

COMMIT="a"*40


class PackageBoundary(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.archive=Path(self.temp.name)/"bundle.zip"
        self.data={}
        for name in v.PAYLOAD:
            if name.startswith(v.BASE) or name in ("tools/genesis/time_machine.py","THIRD_PARTY_NOTICES.txt") or name in v.SENTINEL_PAYLOAD:
                self.data[name]=(v.HERE/name).read_bytes()
            else:
                self.data[name]=b"fixture"
        header=bytearray(120)
        header[:7]=b"\x7fELF\x02\x01\x01"
        struct.pack_into("<HHI",header,16,3,62,1)
        struct.pack_into("<Q",header,32,64)
        struct.pack_into("<HHH",header,52,64,56,1)
        self.data[v.BIN]=bytes(header)
        self.manifest=dict(schema="dur-genesis-package-v1",version="3.0.0-dev",
                           platform="Linux-x64",commit=COMMIT,
                           files={n:{"sha256":v.sha(b),"size":len(b)} for n,b in self.data.items()})

    def make(self,name_override=None,mode=None,duplicate=False,mutate=None):
        members=list(self.data.items())+[("MANIFEST.json",json.dumps(self.manifest).encode())]
        with warnings.catch_warnings():
            warnings.simplefilter("ignore",UserWarning)
            with zipfile.ZipFile(self.archive,"w") as z:
                for name,data in members:
                    actual = name_override if name=="README.md" and name_override else name
                    if duplicate and name=="README.md": actual="LICENSE"
                    m=mode if name=="README.md" and mode is not None else (0o100755 if name==v.BIN else 0o100644)
                    rec=zipfile.ZipInfo(actual)
                    rec.create_system=3
                    rec.external_attr=m<<16
                    if mutate and name=="README.md": data=mutate
                    z.writestr(rec,data)

    def verify(self,commit=COMMIT,target="Linux-x64"):
        return v.inspect(self.archive,target,commit)

    def test_clean(self):
        self.make()
        self.assertEqual(self.verify(),self.data)

    def test_paths(self):
        for path in ["../README.md","/README.md","./README.md","x/../README.md","x\\README.md","extra"]:
            self.make(name_override=path)
            with self.assertRaises(ValueError,msg=path):
                self.verify()
        self.make(duplicate=True)
        with self.assertRaises(ValueError):
            self.verify()

    def test_permissions(self):
        for mode in [0o120777, 0o100777, 0o100755, 0o040755]:
            self.make(mode=mode)
            with self.assertRaises(ValueError,msg=oct(mode)):
                self.verify()

    def test_manifest(self):
        self.make(mutate=b"bad")
        with self.assertRaises(ValueError):
            self.verify()
        self.make()
        with self.assertRaises(ValueError):
            self.verify(commit="b"*40)
        with self.assertRaises(ValueError):
            self.verify(target="macOS-arm64")
        self.manifest["files"]["README.md"]["size"]=True
        self.make()
        with self.assertRaises(ValueError):
            self.verify()

    def test_header_and_trusted_inputs(self):
        self.data[v.BIN]=b"x"*64
        self.manifest["files"][v.BIN]={"size":64,"sha256":v.sha(self.data[v.BIN])}
        self.make()
        with self.assertRaises(ValueError):
            self.verify()
        self.setUp_binary()
        name=v.BASE+"divrem_demo.dur"
        self.data[name]=b"int main(){return 0;}"
        self.manifest["files"][name]={"size":len(self.data[name]),"sha256":v.sha(self.data[name])}
        self.make()
        with self.assertRaises(ValueError):
            self.verify()

    def setUp_binary(self):
        header=bytearray(120)
        header[:7]=b"\x7fELF\x02\x01\x01"
        struct.pack_into("<HHI",header,16,3,62,1)
        struct.pack_into("<Q",header,32,64)
        struct.pack_into("<HHH",header,52,64,56,1)
        self.data[v.BIN]=bytes(header)
        self.manifest["files"][v.BIN]={"size":len(header),"sha256":v.sha(self.data[v.BIN])}

    def test_checker_and_fixture_cannot_be_substituted_with_rehashed_payload(self):
        for name in sorted(v.SENTINEL_PAYLOAD):
            with self.subTest(name=name):
                original=self.data[name]
                altered=original+b"\nsubstitution"
                self.data[name]=altered
                self.manifest["files"][name]={"size":len(altered),"sha256":v.sha(altered)}
                self.make()
                with self.assertRaisesRegex(ValueError,"trusted fixture differs"):
                    self.verify()
                self.data[name]=original
                self.manifest["files"][name]={"size":len(original),"sha256":v.sha(original)}

    def test_checksum(self):
        self.make()
        side=self.archive.with_suffix(".sha256")
        side.write_text(f"{v.sha(self.archive.read_bytes())}  {self.archive.name}\n")
        self.assertEqual(v.inspect(self.archive,"Linux-x64",COMMIT,side),self.data)
        side.write_text("0"*64+"  "+self.archive.name+"\n")
        with self.assertRaises(ValueError):
            v.inspect(self.archive,"Linux-x64",COMMIT,side)


if __name__=="__main__":
    unittest.main()
