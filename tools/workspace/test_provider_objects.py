"""Real Linux provider object, ABI verification and separate C linkage acceptance."""
import hashlib
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile
import unittest
from zipfile import ZipFile

TOOL = Path(__file__).with_name("dur_provider.py").resolve()
EXAMPLE = TOOL.parents[2] / "examples/separate_provider215"
COMPILER = os.environ.get("DUR_TEST_COMPILER")
SUPPORTED = sys.platform == "linux" and platform.machine() == "x86_64" and shutil.which("cc")


@unittest.skipUnless(SUPPORTED and COMPILER, "requires Linux x86-64, cc, rustc target and DUR_TEST_COMPILER")
class ProviderObjects(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.compiler = str(Path(COMPILER).resolve())
        self.interface = EXAMPLE / "math.duri"

    def run_tool(self, *args, error=None):
        value = subprocess.run([sys.executable, TOOL, *args, "--compiler", self.compiler],
                               capture_output=True, text=True, timeout=220)
        if error is None:
            self.assertEqual(value.returncode, 0, value.stderr)
        else:
            self.assertNotEqual(value.returncode, 0, value.stdout)
            self.assertIn(error, value.stderr)
            self.assertNotIn("Traceback", value.stderr)
        return value.stdout.strip()

    def test_independent_provider_objects_are_reproducible_and_link_real_c_consumer(self):
        first, second = self.root / "provider one.zip", self.root / "provider two.zip"
        pin = self.run_tool("build", EXAMPLE / "math.dur", self.interface, "math", first)
        other = self.run_tool("build", EXAMPLE / "math.dur", self.interface, "math", second)
        self.assertEqual(pin, "sha256:" + hashlib.sha256(first.read_bytes()).hexdigest())
        self.assertEqual(pin, other)
        self.assertEqual(first.read_bytes(), second.read_bytes())
        with ZipFile(first) as archive:
            self.assertEqual(archive.namelist(), ["module.duri", "module.h", "module.o", "receipt.json"])
            self.assertTrue(archive.read("module.o").startswith(b"\x7fELF"))
            self.assertNotIn(b"increment", archive.read("module.h"))
        program = self.root / "checked consumer"
        self.assertEqual(self.run_tool("link", self.interface, "math", first, EXAMPLE / "harness.c",
                                       program, "--artifact-pin", pin), "linked")
        self.assertEqual(subprocess.check_output([program], timeout=30), b"42\n")
        original = program.read_bytes()
        self.run_tool("link", self.interface, "math", first, EXAMPLE / "harness.c", program,
                      "--artifact-pin", pin, error="already exists")
        self.assertEqual(program.read_bytes(), original)

    def test_wrong_interface_object_and_artifact_cannot_be_substituted(self):
        provider = self.root / "other.dur"
        provider.write_bytes(b"module lib.math; pub pure bool answer(int x,bool enabled){return enabled;}\n")
        unexpected = self.root / "other.duri"
        unexpected.write_bytes(subprocess.check_output([self.compiler, "emit-interface", provider], timeout=30))
        apart = self.root / "other.zip"
        self.run_tool("build", provider, self.interface, "math", apart,
                      error="does not match expected interface")
        self.assertFalse(apart.exists())
        wrong_pin = self.run_tool("build", provider, unexpected, "math", apart)
        untouched = self.root / "not-linked"
        self.run_tool("link", self.interface, "math", apart, EXAMPLE / "harness.c", untouched,
                      "--artifact-pin", wrong_pin, error="expected interface")
        self.assertFalse(untouched.exists())
        with ZipFile(apart) as archive:
            other_obj = archive.extract("module.o", self.root)
        mismatch = subprocess.run([self.compiler, "verify-interface-object", self.interface, "math", other_obj],
                                  capture_output=True, text=True, timeout=30)
        self.assertNotEqual(mismatch.returncode, 0)
        self.assertIn("unexpected symbol", mismatch.stderr)
        provider.write_bytes((EXAMPLE / "math.dur").read_bytes().replace(b"module lib.math;", b"module other.math;"))
        unexpected.write_bytes(subprocess.check_output([self.compiler, "emit-interface", provider], timeout=30))
        foreign = self.root / "different-module.zip"
        self.run_tool("build", provider, unexpected, "math", foreign)
        with ZipFile(foreign) as archive:
            foreign_obj = archive.extract("module.o", self.root)
        mismatch = subprocess.run([self.compiler, "verify-interface-object", self.interface, "math", foreign_obj],
                                  capture_output=True, text=True, timeout=30)
        self.assertNotEqual(mismatch.returncode, 0)
        self.assertIn("unexpected symbol", mismatch.stderr)
        correct = self.root / "correct.zip"
        good_pin = self.run_tool("build", EXAMPLE / "math.dur", self.interface, "math", correct)
        correct.write_bytes(correct.read_bytes() + b"x")
        self.run_tool("link", self.interface, "math", correct, EXAMPLE / "harness.c", untouched,
                      "--artifact-pin", good_pin, error="artifact pin mismatch")
        self.assertFalse(untouched.exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
