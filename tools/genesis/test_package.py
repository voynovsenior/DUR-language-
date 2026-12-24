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

import package


def elf_header():
    data = bytearray(120)
    data[:7] = b"\x7fELF\x02\x01\x01"
    struct.pack_into("<HHI", data, 16, 3, 62, 1)
    struct.pack_into("<Q", data, 32, 64)
    struct.pack_into("<HHH", data, 52, 64, 56, 1)
    return bytes(data)


def macho_header():
    return struct.pack("<IIIIIIIIII", 0xFEEDFACF, 0x0100000C, 0, 2, 1, 8, 0, 0, 1, 8)


class PackageTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name)
        self.root = self.directory / "source"
        for name in package.PAYLOAD:
            p = self.root / name
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(name + "\n")
        self.binary = self.directory / "dur-genesis"
        self.binary.write_bytes(elf_header())
        self.binary.chmod(0o755)
        self.commit = "a" * 40
        self.host = patch("package.native_host", return_value="Linux-x64").start()
        self.addCleanup(patch.stopall)
        self.runner = patch("package.subprocess.run", return_value=subprocess.CompletedProcess(
            [], 0, package.VERSION_STDOUT, b""
        )).start()

    def build(self, name="dist"):
        return package.build_package(self.binary, "Linux-x64", self.commit,
                                     self.directory / name, root=self.root)

    def test_reproducibility_manifest_and_metadata(self):
        first, sha = self.build()
        second, sha2 = self.build("again")
        self.assertEqual(first.read_bytes(), second.read_bytes())
        self.assertEqual(sha.read_bytes(), sha2.read_bytes())
        self.assertEqual(sha.read_text(), f"{hashlib.sha256(first.read_bytes()).hexdigest()}  {first.name}\n")
        with zipfile.ZipFile(first) as z:
            names = sorted((package.MANIFEST_PATH, package.BINARY_PATH, *package.PAYLOAD))
            self.assertEqual(z.namelist(), names)
            self.assertEqual(z.testzip(), None)
            for info in z.infolist():
                self.assertEqual(info.create_system, 3)
                mode = info.external_attr >> 16
                self.assertTrue(stat.S_ISREG(mode))
                self.assertEqual(stat.S_IMODE(mode), 0o755 if info.filename == package.BINARY_PATH else 0o644)
                self.assertEqual(info.date_time, (1980, 1, 1, 0, 0, 0))
            manifest = json.loads(z.read(package.MANIFEST_PATH))
            self.assertEqual(manifest["commit"], self.commit)
            self.assertEqual(manifest["platform"], "Linux-x64")
            self.assertEqual(manifest["schema"], "dur-genesis-package-v1")
            self.assertEqual(manifest["version"], "3.0.0-dev")
            self.assertEqual(set(manifest["files"]), set(names) - {package.MANIFEST_PATH})
            for name, metadata in manifest["files"].items():
                data = z.read(name)
                self.assertEqual(metadata, {"size": len(data), "sha256": hashlib.sha256(data).hexdigest()})

    def test_header_architecture_and_execution_gate(self):
        package.validate_binary_header(elf_header(), "Linux-x64")
        package.validate_binary_header(macho_header(), "macOS-arm64")
        for data, target in [
            (macho_header(), "Linux-x64"), (elf_header(), "macOS-arm64"),
            (elf_header()[:64], "Linux-x64"), (macho_header()[:32], "macOS-arm64"),
            (elf_header()[:18] + b"\xb7\x00" + elf_header()[20:], "Linux-x64"),
            (macho_header()[:4] + b"\x07\x00\x00\x01" + macho_header()[8:], "macOS-arm64"),
            (b"#!/bin/sh", "Linux-x64"),
        ]:
            with self.assertRaises(ValueError):
                package.validate_binary_header(data, target)
        self.binary.write_bytes(b"#!/bin/sh")
        with self.assertRaises(ValueError):
            self.build()
        self.runner.assert_not_called()

    def test_wrong_version_wrong_host_and_nonexecutable(self):
        self.runner.return_value = subprocess.CompletedProcess([], 0, b"DUR 2.1.5\n", b"")
        with self.assertRaises(ValueError):
            self.build()
        self.runner.reset_mock()
        self.host.return_value = "macOS-arm64"
        with self.assertRaises(ValueError):
            self.build()
        self.host.return_value = "Linux-x64"
        self.binary.chmod(0o644)
        with self.assertRaises(ValueError):
            self.build()
        self.runner.assert_not_called()

    def test_refuse_overwrite_even_if_only_checksum_exists(self):
        archive, sha = self.build()
        with self.assertRaises(FileExistsError):
            self.build()
        archive.unlink()
        with self.assertRaises(FileExistsError):
            self.build()
        self.assertFalse(archive.exists())
        self.assertTrue(sha.exists())

    def test_bad_commit_missing_file_and_symlinks(self):
        self.commit = "short"
        with self.assertRaises(ValueError):
            self.build()
        self.commit = "a" * 40
        p = self.root / package.PAYLOAD[0]
        p.unlink()
        with self.assertRaises(FileNotFoundError):
            self.build()
        p.symlink_to(self.binary)
        with self.assertRaises(ValueError):
            self.build()
        self.binary.unlink()
        self.binary.symlink_to(p)
        with self.assertRaises(ValueError):
            self.build()
        self.assertFalse(list((self.directory / "dist").glob("*.zip")))


if __name__ == "__main__":
    unittest.main()
