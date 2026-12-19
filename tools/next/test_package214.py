"""Checks of the packaging boundary independent of a native compiler build."""
from pathlib import Path
import tempfile
import unittest
from zipfile import ZipFile

from package214 import extract, make_archive


class Packaging(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.exe = self.root / "compiler"
        self.exe.write_bytes(b"fixture executable bytes")
        self.readme = self.root / "readme"
        self.readme.write_text("test", encoding="utf-8")
        self.inputs = {"compiler": self.exe, "notes.txt": self.readme}
        self.archive = self.root / "artifact.zip"
        make_archive(self.archive, self.inputs, "pkg", "compiler")

    def test_extract_exact_inventory(self):
        dest = self.root / "dest"
        extract(self.archive, dest, {"pkg/compiler", "pkg/notes.txt"})
        self.assertEqual(self.exe.read_bytes(), (dest / "pkg/compiler").read_bytes())
        self.assertEqual(self.readme.read_bytes(), (dest / "pkg/notes.txt").read_bytes())

    def test_mismatch_refused_before_extraction(self):
        dest = self.root / "dest"
        with self.assertRaises(ValueError):
            extract(self.archive, dest, {"pkg/compiler"})
        self.assertFalse(dest.exists())

    def test_missing_input_refused(self):
        with self.assertRaises(ValueError):
            make_archive(self.root / "bad.zip", {"gone": self.root / "absent"}, "pkg", "compiler")

    def test_permissions_and_identical_inputs(self):
        again = self.root / "again.zip"
        make_archive(again, dict(reversed(self.inputs.items())), "pkg", "compiler")
        self.assertEqual(again.read_bytes(), self.archive.read_bytes())
        with ZipFile(self.archive) as z:
            self.assertEqual((z.getinfo("pkg/compiler").external_attr >> 16) & 0o777, 0o755)
            self.assertEqual((z.getinfo("pkg/notes.txt").external_attr >> 16) & 0o777, 0o644)


if __name__ == "__main__":
    unittest.main()
