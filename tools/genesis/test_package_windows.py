"""Portable structural tests. PE samples are synthetic bytes, never executed."""
import hashlib
import json
from pathlib import Path
import stat
import struct
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import zipfile

import package_windows as pack


def pe_image():
    image = bytearray(1024)
    image[:2] = b"MZ"
    struct.pack_into("<I", image, 0x3c, 0x80)
    image[0x80:0x84] = b"PE\0\0"
    struct.pack_into("<HHIIIHH", image, 0x84, 0x8664, 1, 0, 0, 0, 240, 0x22)
    opt = 0x98
    struct.pack_into("<H", image, opt, 0x20b)
    struct.pack_into("<I", image, opt+16, 0x1000)
    struct.pack_into("<II", image, opt+32, 4096, 512)
    struct.pack_into("<II", image, opt+56, 8192, 512)
    struct.pack_into("<H", image, opt+68, 3)
    struct.pack_into("<I", image, opt+108, 16)
    section = opt+240
    image[section:section+5] = b".text"
    struct.pack_into("<IIII", image, section+8, 24, 0x1000, 512, 512)
    struct.pack_into("<I", image, section+36, 0x60000020)
    return bytes(image)


def changed(data, fmt, offset, value):
    out = bytearray(data)
    struct.pack_into(fmt,out,offset,value)
    return bytes(out)


class WindowsPackageTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name)
        self.root = self.directory / "source"
        for name in pack.PAYLOAD:
            p = self.root / name
            p.parent.mkdir(parents=True,exist_ok=True)
            p.write_bytes((name+"\n").encode())
        self.binary = self.directory / "dur-genesis.exe"
        self.binary.write_bytes(pe_image())
        self.commit = "d"*40
        self.host = patch("package_windows.native_host",return_value=pack.PLATFORM).start()
        self.runner = patch("package_windows.subprocess.run",return_value=subprocess.CompletedProcess(
            [],0,pack.VERSION_STDOUT,b"")).start()
        self.addCleanup(patch.stopall)

    def build(self,name="dist"):
        return pack.build_package(self.binary,self.commit,self.directory/name,root=self.root)

    def test_determinism_manifest_payload_and_sidecar(self):
        archive,checksum = self.build()
        other,other_checksum = self.build("again")
        self.assertEqual(archive.name,"DUR-Genesis-3.0.0-dev-Windows-x64.zip")
        self.assertEqual(archive.read_bytes(),other.read_bytes())
        self.assertEqual(checksum.read_bytes(),other_checksum.read_bytes())
        self.assertEqual(checksum.read_bytes(),f"{hashlib.sha256(archive.read_bytes()).hexdigest()}  {archive.name}\n".encode())
        with zipfile.ZipFile(archive) as z:
            names = sorted((pack.MANIFEST_PATH,pack.BINARY_PATH,*pack.PAYLOAD))
            self.assertEqual(z.namelist(),names)
            self.assertEqual(len(names),36)
            self.assertFalse(any("/sentinel/" in x for x in names))
            self.assertIsNone(z.testzip())
            for info in z.infolist():
                self.assertEqual(info.create_system,3)
                mode=info.external_attr>>16
                self.assertTrue(stat.S_ISREG(mode))
                self.assertEqual(stat.S_IMODE(mode),0o755 if info.filename==pack.BINARY_PATH else 0o644)
                self.assertEqual(info.date_time,(1980,1,1,0,0,0))
                self.assertEqual(info.compress_type,zipfile.ZIP_STORED)
            manifest=json.loads(z.read(pack.MANIFEST_PATH))
            self.assertEqual((manifest["schema"],manifest["version"],manifest["platform"],manifest["commit"]),
                             (pack.SCHEMA,pack.VERSION,pack.PLATFORM,self.commit))
            self.assertEqual(set(manifest["files"]),set(names)-{pack.MANIFEST_PATH})
            for name,metadata in manifest["files"].items():
                data=z.read(name)
                self.assertEqual(metadata,{"size":len(data),"sha256":hashlib.sha256(data).hexdigest()})

    def test_strict_pe_gates_before_execution(self):
        valid=pe_image()
        pack.validate_binary_header(valid)
        cases=[
            b"ELF\0",valid[:63],valid[:0x84],valid[:511],
            changed(valid,"<I",0x3c,0xffffffff),
            changed(valid,"<H",0x84,0xaa64), # ARM64
            changed(valid,"<H",0x84,0x14c),  # x86
            changed(valid,"<H",0x86,0),
            changed(valid,"<H",0x96,0x2022), # DLL
            changed(valid,"<H",0x96,0x122),  # 32-bit image flag
            changed(valid,"<H",0x98,0x10b),  # PE32
            changed(valid,"<H",0x98+68,2),   # GUI
            changed(valid,"<I",0x98+108,17),
            changed(valid,"<I",0x98+16,0x1018), # past executable virtual bytes
            changed(valid,"<I",0x98+240+20,0xfffffe00),
            changed(valid,"<I",0x98+240+36,0x40000040), # non-executable
        ]
        for data in cases:
            self.binary.write_bytes(data)
            with self.assertRaises(ValueError):
                self.build()
        self.runner.assert_not_called()

    def test_native_host_version_and_file_name(self):
        self.host.return_value="Linux-x64"
        with self.assertRaises(ValueError):
            self.build()
        self.runner.assert_not_called()
        self.host.return_value=pack.PLATFORM
        self.runner.return_value=subprocess.CompletedProcess([],0,b"DUR 2.1.5\n",b"")
        with self.assertRaises(ValueError):
            self.build()
        self.runner.return_value=subprocess.CompletedProcess([],0,pack.VERSION_STDOUT[:-1]+b"\r\n",b"")
        self.build()
        self.binary=self.directory/"wrong.bin"
        self.binary.write_bytes(pe_image())
        with self.assertRaises(ValueError):
            self.build("other")

    def test_no_overwrite_even_missing_one_output(self):
        archive,checksum=self.build()
        with self.assertRaises(FileExistsError):
            self.build()
        archive.unlink()
        with self.assertRaises(FileExistsError):
            self.build()
        self.assertFalse(archive.exists())
        self.assertTrue(checksum.exists())

    def test_atomic_no_clobber_rollback_when_second_link_fails(self):
        actual=pack.os.link
        def fail_second(src,dst):
            if str(dst).endswith(".sha256"):
                raise FileExistsError("competing checksum publication")
            return actual(src,dst)
        with patch("package_windows.os.link",side_effect=fail_second),self.assertRaises(FileExistsError):
            self.build()
        self.assertFalse(list((self.directory/"dist").glob("*.zip")))
        with patch("package_windows.os.link",side_effect=OSError("unsupported filesystem")),self.assertRaises(OSError):
            self.build("no-hardlinks")
        self.assertFalse(list((self.directory/"no-hardlinks").glob("*.zip")))

    def test_source_file_and_commit_validation(self):
        self.commit="short"
        with self.assertRaises(ValueError):
            self.build()
        self.commit="d"*40
        p=self.root/pack.PAYLOAD[0]
        p.unlink()
        with self.assertRaises(FileNotFoundError):
            self.build()
        if hasattr(p,"symlink_to"):
            try:
                p.symlink_to(self.binary)
            except OSError:
                self.skipTest("symlinks are unavailable on this host")
            with self.assertRaises(ValueError):
                self.build()


if __name__=="__main__":
    unittest.main()
