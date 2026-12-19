"""Real Linux provider object, ABI verification and separate C linkage acceptance."""
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import struct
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

    def test_dur_main_links_real_external_provider_without_any_c_main(self):
        provider = self.root / "provider.dur"
        provider.write_bytes((EXAMPLE / "math.dur").read_bytes())
        artifact = self.root / "provider.zip"
        pin = self.run_tool("build", provider, self.interface, "math", artifact)
        provider.unlink()
        self.assertFalse((self.root / "lib").exists())
        entry = self.root / "main.dur"
        entry.write_bytes((EXAMPLE / "main.dur").read_bytes())
        output = self.root / "dur consumer"
        self.assertEqual(self.run_tool("link-dur", self.interface, "math", artifact, entry,
                                       output, "--artifact-pin", pin), "linked")
        self.assertEqual(subprocess.check_output([output], timeout=30), b"42\n")
        generated = self.root / "lowered"
        subprocess.run([self.compiler, "emit-provider-consumer", entry, self.interface, "math", generated],
                       check=True, timeout=30)
        consumer = (generated / "consumer.rs").read_text()
        bridge = (generated / "bridge.rs").read_text()
        self.assertIn("#![forbid(unsafe_code)]", consumer)
        self.assertNotIn("unsafe {", consumer)
        self.assertIn("dur_provider_bridge::call_", consumer)
        self.assertIn("dur_provider_v1_math_m6c69622e6d617468_f616e73776572_ri_pib", bridge)
        invalid = self.root / "not-linked"
        entry.write_bytes(entry.read_bytes().replace(b"answer(41, true)", b"answer(true, 41)"))
        self.run_tool("link-dur", self.interface, "math", artifact, entry, invalid,
                      "--artifact-pin", pin, error="type mismatch")
        self.assertFalse(invalid.exists())

    def test_dur_linked_provider_canonical_bool_and_arithmetic_trap(self):
        source = self.root / "provider.dur"
        source.write_bytes(b"module lib.math; pub pure bool ready(bool v){return !v;} "
                           b"pub pure int divide(int divisor){return 42/divisor;}\n")
        contract = self.root / "provider.duri"
        contract.write_bytes(subprocess.check_output([self.compiler, "emit-interface", source], timeout=30))
        artifact = self.root / "provider.zip"
        pin = self.run_tool("build", source, contract, "math", artifact)
        source.unlink()
        entry = self.root / "main.dur"
        entry.write_bytes(b"module app scoped; import lib.math; pure int main(){"
                          b"if(lib.math.ready(false)){return lib.math.divide(1);} return 0;}")
        accepted = self.root / "accepted"
        self.run_tool("link-dur", contract, "math", artifact, entry, accepted, "--artifact-pin", pin)
        self.assertEqual(subprocess.check_output([accepted], timeout=30), b"42\n")
        entry.write_bytes(entry.read_bytes().replace(b"divide(1)", b"divide(0)"))
        trap = self.root / "trap"
        self.run_tool("link-dur", contract, "math", artifact, entry, trap, "--artifact-pin", pin)
        failed = subprocess.run([trap], capture_output=True, timeout=30)
        self.assertEqual(failed.returncode, 1)
        self.assertEqual(failed.stdout, b"")
        self.assertIn(b"provider trap: arithmetic", failed.stderr)

    @unittest.skipUnless(shutil.which("nm"), "requires GNU nm final ELF verification")
    def test_two_dur_provider_objects_keep_disjoint_symbols_and_attest_final_link(self):
        bindings = {}
        for module in ("scale", "math"):
            source = self.root / (module + ".dur")
            source.write_bytes((EXAMPLE / (module + ".dur")).read_bytes())
            expected = EXAMPLE / (module + ".duri")
            artifact = self.root / (module + ".zip")
            pin = self.run_tool("build", source, expected, "calc", artifact)
            source.unlink()
            bindings[module] = ("--provider", expected, "calc", artifact, pin)

        consumer = self.root / "main.dur"
        consumer.write_bytes((EXAMPLE / "main-many.dur").read_bytes())
        self.assertFalse((self.root / "lib").exists())
        binary = self.root / "linked consumer"
        result = self.run_tool("link-dur-many", consumer, binary, *bindings["scale"], *bindings["math"])
        proof = json.loads(result)
        self.assertEqual(proof["format"], "dur-multi-provider-link-v1")
        self.assertEqual(proof["target"], "linux-x86_64-gnu")
        self.assertEqual(proof["binary_pin"], "sha256:" + hashlib.sha256(binary.read_bytes()).hexdigest())
        self.assertEqual(subprocess.check_output([binary], timeout=30), b"42\n")
        self.assertEqual([row["module"] for row in proof["providers"]], ["lib.math", "lib.scale"])
        names = set()
        for row in proof["providers"]:
            module = row["module"].split(".")[1]
            _, expected, namespace, artifact, pin = bindings[module]
            self.assertEqual(row["artifact_pin"], pin)
            self.assertEqual(row["namespace"], namespace)
            self.assertEqual(row["contract_pin"], "sha256:" + hashlib.sha256(expected.read_bytes()).hexdigest())
            with ZipFile(artifact) as package:
                self.assertEqual(row["object_pin"],
                                 "sha256:" + hashlib.sha256(package.read("module.o")).hexdigest())
            self.assertEqual(len(row["exports"]), 1 if module == "math" else 2)  # retains unused backup()
            self.assertTrue(names.isdisjoint(row["exports"]))
            names.update(row["exports"])
        exported = subprocess.check_output(["nm", "-g", "--defined-only", "--format=posix", binary], text=True)
        self.assertEqual(names, {row.split()[0] for row in exported.splitlines()
                                 if row.startswith("dur_provider_v1_")})
        absent = self.root / "not-linked"
        self.run_tool("link-dur-many", consumer, absent, *bindings["math"], *bindings["math"],
                      error="duplicate provider module binding")
        self.assertFalse(absent.exists())
        wrong = (*bindings["scale"][:-1], bindings["math"][-1])
        self.run_tool("link-dur-many", consumer, absent, *bindings["math"], *wrong,
                      error="provider artifact pin mismatch")
        self.assertFalse(absent.exists())

    @unittest.skipUnless(os.environ.get("DUR_TEST_AARCH64_QEMU") and os.environ.get("DUR_TEST_AARCH64_SYSROOT"),
                         "set QEMU and GNU sysroot to exercise the Linux AArch64 cross-runtime")
    def test_two_aarch64_provider_objects_link_and_execute_via_qemu(self):
        target = ("--target", "linux-aarch64-gnu")
        qemu = os.environ["DUR_TEST_AARCH64_QEMU"]
        sysroot = os.environ["DUR_TEST_AARCH64_SYSROOT"]
        linker = os.environ.get("DUR_TEST_AARCH64_LINKER", "aarch64-linux-gnu-gcc")
        nm = os.environ.get("DUR_TEST_AARCH64_NM", "aarch64-linux-gnu-nm")
        tools = (*target, "--linker", linker, "--nm", nm)
        entries = {}
        for module in ("math", "scale"):
            provider = self.root / (module + ".dur")
            data = (EXAMPLE / (module + ".dur")).read_bytes()
            if module == "scale":
                data = data.replace(b"value * 2", b"200 / value")
            provider.write_bytes(data)
            expected = EXAMPLE / (module + ".duri")
            archive = self.root / (module + "-arm.zip")
            pin = self.run_tool("build", provider, expected, "calc", archive, *target)
            provider.unlink()
            entries[module] = ("--provider", expected, "calc", archive, pin)
            with ZipFile(archive) as bundle:
                self.assertEqual(json.loads(bundle.read("receipt.json"))["target"], "linux-aarch64-gnu")
                blob = bundle.read("module.o")
                self.assertEqual(struct.unpack_from("<HH", blob, 16), (1, 183))
                if module == "math":
                    (self.root / "math-arm.o").write_bytes(blob)
        source = self.root / "main.dur"
        source.write_bytes(b"module app scoped; import lib.math; import lib.scale; "
                           b"pure int main(){if(lib.scale.backup(false)){"
                           b"return lib.math.answer(21,true)+lib.scale.answer(10,true);}return 0;}")
        binary = self.root / "cross-dur"
        proof = json.loads(self.run_tool("link-dur-many", source, binary, *entries["math"], *entries["scale"], *tools))
        self.assertEqual(proof["target"], "linux-aarch64-gnu")
        self.assertEqual(proof["binary_pin"], "sha256:" + hashlib.sha256(binary.read_bytes()).hexdigest())
        self.assertEqual(struct.unpack_from("<H", binary.read_bytes(), 18)[0], 183)
        self.assertEqual([row["module"] for row in proof["providers"]], ["lib.math", "lib.scale"])
        exports = {symbol for row in proof["providers"] for symbol in row["exports"]}
        self.assertEqual(len(exports), 3)
        final_symbols = subprocess.check_output([nm, "-g", "--defined-only", "--format=posix", binary],
                                                text=True, timeout=30)
        self.assertEqual(exports, {row.split()[0] for row in final_symbols.splitlines()
                                   if row.startswith("dur_provider_v1_")})
        self.assertEqual(subprocess.check_output([qemu, "-L", sysroot, binary], timeout=30), b"42\n")
        source.write_bytes(source.read_bytes().replace(b"answer(10,true)", b"answer(0,true)"))
        trap = self.root / "cross-trap"
        self.run_tool("link-dur-many", source, trap, *entries["math"], *entries["scale"], *tools)
        trapped = subprocess.run([qemu, "-L", sysroot, trap], capture_output=True, timeout=30)
        self.assertEqual(trapped.returncode, 1)
        self.assertEqual(trapped.stdout, b"")
        self.assertIn(b"provider trap: arithmetic", trapped.stderr)

        arm_object = self.root / "math-arm.o"
        wrong_machine = subprocess.run([self.compiler, "verify-interface-object", "--target",
                                        "linux-x86_64-gnu", self.interface, "calc", arm_object],
                                       capture_output=True, text=True, timeout=30)
        self.assertNotEqual(wrong_machine.returncode, 0)
        self.assertIn("requested target", wrong_machine.stderr)
        wrong_contract = subprocess.run([self.compiler, "verify-interface-object", *target,
                                         EXAMPLE / "scale.duri", "calc", arm_object],
                                        capture_output=True, text=True, timeout=30)
        self.assertNotEqual(wrong_contract.returncode, 0)
        self.assertIn("unexpected symbol", wrong_contract.stderr)
        amd = self.root / "math-amd.zip"
        amd_pin = self.run_tool("build", EXAMPLE / "math.dur", self.interface, "calc", amd)
        bad = self.root / "must-not-link"
        self.run_tool("link-dur-many", source, bad, "--provider", self.interface, "calc", amd, amd_pin,
                      *entries["scale"], *tools, error="provider receipt does not match target")
        self.assertFalse(bad.exists())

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
