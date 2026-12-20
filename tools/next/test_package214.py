"""Checks of the packaging boundary independent of a native compiler build."""
import os
from pathlib import Path
import tempfile
import unittest
from zipfile import ZipFile

from package214 import DEV_215_FILES, GRADEBOOK_215, GRADEBOOK_FILES_215, GRADEBOOK_RUNNER_215, extract, make_archive, verify_gradebook
import zip_lsp215 as editor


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

    def test_editor_smoke_rejects_truncation_or_an_extra_response(self):
        def reply(ident):
            payload = ('{"jsonrpc":"2.0","id":%d,"result":null}' % ident).encode()
            return b"Content-Length: " + str(len(payload)).encode() + b"\r\n\r\n" + payload
        correct = b"".join(reply(i) for i in range(1, 5))
        self.assertEqual(editor._read_replies(correct), [None] * 4)
        for malformed in (correct[:-1], correct + reply(5), reply(3) + correct, b""):
            with self.subTest(malformed=malformed[:80]), self.assertRaises(ValueError):
                editor._read_replies(malformed)

    @unittest.skipUnless(os.environ.get("DUR_TEST_COMPILER"), "set DUR_TEST_COMPILER for extracted gradebook smoke")
    def test_gradebook_from_relocated_zip(self):
        src = Path(__file__).resolve().parents[2]
        compiler = Path(os.environ["DUR_TEST_COMPILER"]).resolve(strict=True)
        executable = "dur-next.exe" if os.name == "nt" else "dur-next"
        names = {*GRADEBOOK_FILES_215, GRADEBOOK_RUNNER_215}
        self.assertTrue(names <= set(DEV_215_FILES))
        files = {executable: compiler, **{n: src / n for n in names}}
        archive = self.root / "sample.zip"
        make_archive(archive, files, "pkg", executable)
        dest = self.root / "relocated sample"
        extract(archive, dest, {"pkg/" + name for name in files})
        env = dict(os.environ, CARGO_NET_OFFLINE="true")
        sans = dict(env, PATH=str(self.root / "no-tools"))
        pkg = dest / "pkg"
        verify_gradebook(pkg, pkg / executable, self.root, env, sans)
        (pkg / GRADEBOOK_215 / "scale.dur").unlink()
        with self.assertRaises(RuntimeError):
            verify_gradebook(pkg, pkg / executable, self.root, env, sans)

    @unittest.skipUnless(os.environ.get("DUR_TEST_COMPILER"), "set DUR_TEST_COMPILER to exercise an actual ZIP")
    def test_editor_and_compiler_from_relocated_zip(self):
        src = Path(__file__).resolve().parents[2]
        compiler = Path(os.environ["DUR_TEST_COMPILER"]).resolve(strict=True)
        executable = "dur-next.exe" if os.name == "nt" else "dur-next"
        files = {executable: compiler, "tools/lsp/dur_lsp.py": src / "tools/lsp/dur_lsp.py"}
        archive = self.root / "editor.zip"
        make_archive(archive, files, "pkg", executable)
        dest = self.root / "relocated compiler"
        extract(archive, dest, {"pkg/" + name for name in files})
        env = dict(os.environ, PATH=str(self.root / "empty-path"), CARGO_NET_OFFLINE="true")
        (self.root / "empty-path").mkdir()
        editor.verify(dest / "pkg", dest / "pkg" / executable, self.root, env)
        self.assertEqual((dest / "pkg" / "tools/lsp/dur_lsp.py").read_bytes(),
                         (src / "tools/lsp/dur_lsp.py").read_bytes())


if __name__ == "__main__":
    unittest.main()
