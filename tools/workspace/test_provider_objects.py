"""Real ELF/Mach-O provider objects and separately linked consumers."""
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
HOST_ARCH = platform.machine()
MAC = sys.platform == "darwin" and HOST_ARCH in ("arm64", "x86_64")
SUPPORTED = (MAC or (sys.platform == "linux" and HOST_ARCH in ("x86_64", "aarch64"))) and shutil.which("cc")
HOST_TARGET = ("macos-arm64" if HOST_ARCH == "arm64" else "macos-x64") if MAC else "linux-" + HOST_ARCH + "-gnu"


@unittest.skipUnless(SUPPORTED and COMPILER, "requires supported GNU Linux or macOS, cc, rustc target, and DUR_TEST_COMPILER")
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
            output = archive.read("module.o")
            self.assertTrue(output.startswith(b"\xcf\xfa\xed\xfe" if MAC else b"\x7fELF"))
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
        self.assertEqual(proof["target"], HOST_TARGET)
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
        flags = ["-g", "-U", "-P"] if MAC else ["-g", "--defined-only", "--format=posix"]
        exported = subprocess.check_output(["nm", *flags, binary], text=True)
        prefix = "_dur_provider_v1_" if MAC else "dur_provider_v1_"
        self.assertEqual(names, {row.split()[0][1 if MAC else 0:] for row in exported.splitlines()
                                 if row.startswith(prefix)})
        absent = self.root / "not-linked"
        self.run_tool("link-dur-many", consumer, absent, *bindings["math"], *bindings["math"],
                      error="duplicate provider module binding")
        self.assertFalse(absent.exists())
        wrong = (*bindings["scale"][:-1], bindings["math"][-1])
        self.run_tool("link-dur-many", consumer, absent, *bindings["math"], *wrong,
                      error="provider artifact pin mismatch")
        self.assertFalse(absent.exists())

    def test_driver_reporting_a_different_gnu_architecture_cannot_link(self):
        wrong = "x86_64" if HOST_ARCH == "aarch64" else "aarch64"
        driver = self.root / "wrong-gnu-driver"
        driver.write_text("#!/bin/sh\n"
                          '[ "$#" = 1 ] && [ "$1" = -dumpmachine ] || exit 99\n'
                          f"printf '%s\\n' {wrong}-linux-gnu\n")
        driver.chmod(0o700)
        artifact = self.root / "provider.zip"
        pin = self.run_tool("build", EXAMPLE / "math.dur", self.interface, "math", artifact)
        output = self.root / "must-not-link"
        self.run_tool("link-dur", self.interface, "math", artifact, EXAMPLE / "main.dur", output,
                      "--artifact-pin", pin, "--linker", driver, error="link driver target mismatch")
        self.assertFalse(output.exists())

    @unittest.skipUnless(HOST_ARCH == "aarch64", "requires native AArch64 GNU, not x86/QEMU cross-run")
    def test_provider_objects_on_native_aarch64_gnu_host(self):
        self.assertEqual(os.uname().machine, "aarch64")
        with Path(self.compiler).open("rb") as file:
            host_header = file.read(64)
        self.assertEqual(host_header[:7], b"\x7fELF\x02\x01\x01")
        self.assertEqual(struct.unpack_from("<H", host_header, 18)[0], 183)

        descriptors = []
        for module in ("math", "scale"):
            # Invoke the native host defaults deliberately. The module inputs
            # are different from the one real DUR consumer below.
            provider = self.root / (module + ".dur")
            provider.write_bytes((EXAMPLE / (module + ".dur")).read_bytes())
            expected = EXAMPLE / (module + ".duri")
            artifact = self.root / (module + "-native.zip")
            pin = self.run_tool("build", provider, expected, "calc", artifact)
            provider.unlink()
            with ZipFile(artifact) as bundle:
                self.assertEqual(json.loads(bundle.read("receipt.json"))["target"], "linux-aarch64-gnu")
                self.assertEqual(struct.unpack_from("<HH", bundle.read("module.o"), 16), (1, 183))
            descriptors.extend(("--provider", expected, "calc", artifact, pin))
        entry = self.root / "main.dur"
        entry.write_bytes((EXAMPLE / "main-many.dur").read_bytes())
        binary = self.root / "native-arm-consumer"
        proof = json.loads(self.run_tool("link-dur-many", entry, binary, *descriptors))
        self.assertEqual(proof["target"], "linux-aarch64-gnu")
        data = binary.read_bytes()
        self.assertEqual(struct.unpack_from("<H", data, 18)[0], 183)
        self.assertEqual(proof["binary_pin"], "sha256:" + hashlib.sha256(data).hexdigest())
        self.assertEqual(subprocess.check_output([binary], timeout=30), b"42\n")
        expected_exports = {name for row in proof["providers"] for name in row["exports"]}
        self.assertEqual(len(expected_exports), 3)
        native_symbols = subprocess.check_output(["nm", "-g", "--defined-only", "--format=posix", binary],
                                                 text=True, timeout=30)
        self.assertEqual(expected_exports, {row.split()[0] for row in native_symbols.splitlines()
                                            if row.startswith("dur_provider_v1_")})
        print("Native Linux AArch64 GNU: EM_AARCH64 host and executable; "
              "two providers, three exact ELF exports, direct DUR result 42")

    @unittest.skipUnless(HOST_ARCH == "x86_64" and os.environ.get("DUR_TEST_AARCH64_QEMU")
                         and os.environ.get("DUR_TEST_AARCH64_SYSROOT"),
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

    @unittest.skipUnless(sys.platform == "linux" and os.environ.get("DUR_TEST_MACOS_CROSS") == "1",
                         "enable the installed Apple Rust target to verify genuine cross-built Mach-O")
    def test_cross_built_macos_object_can_be_inspected_without_link_tools(self):
        target = ("--target", "macos-arm64")
        archive = self.root / "provider-mac.zip"
        pin = self.run_tool("build", EXAMPLE / "math.dur", self.interface, "math", archive, *target)
        self.assertEqual(pin, "sha256:" + hashlib.sha256(archive.read_bytes()).hexdigest())
        with ZipFile(archive) as bundle:
            native = bundle.read("module.o")
            self.assertEqual(struct.unpack_from("<4I", native), (0xFEEDFACF, 0x0100000C, 0, 1))
            self.assertEqual(json.loads(bundle.read("receipt.json"))["target"], "macos-arm64")
            raw = Path(bundle.extract("module.o", self.root))
        inspected = subprocess.check_output([sys.executable, TOOL, "inspect", self.interface, "math", archive,
                                             *target, "--artifact-pin", pin, "--compiler", self.compiler],
                                            env=dict(os.environ, PATH=""), timeout=30)
        proof = json.loads(inspected)
        self.assertEqual(proof["target"], "macos-arm64")
        self.assertEqual(proof["object_pin"], "sha256:" + hashlib.sha256(native).hexdigest())
        self.run_tool("inspect", EXAMPLE / "scale.duri", "math", archive, *target, "--artifact-pin", pin,
                      error="provider does not match expected interface")
        mismatch = subprocess.run([self.compiler, "verify-interface-object", "--target",
                                   "linux-aarch64-gnu", self.interface, "math", raw],
                                  capture_output=True, text=True, timeout=30)
        self.assertNotEqual(mismatch.returncode, 0)
        self.assertIn("requested target", mismatch.stderr)
        elf = self.root / "elf.zip"
        self.run_tool("build", EXAMPLE / "math.dur", self.interface, "math", elf)
        with ZipFile(elf) as bundle:
            wrong = self.root / "elf-as-macho.o"
            wrong.write_bytes(bundle.read("module.o"))
        mismatch = subprocess.run([self.compiler, "verify-interface-object", *target, self.interface, "math", wrong],
                                  capture_output=True, text=True, timeout=30)
        self.assertNotEqual(mismatch.returncode, 0)
        self.assertIn("Mach-O object", mismatch.stderr)
        self.run_tool("link-dur", self.interface, "math", archive, EXAMPLE / "main.dur", self.root / "not-linked",
                      *target, "--artifact-pin", pin, error="requires a matching native Mac host")
        self.assertFalse((self.root / "not-linked").exists())

    @unittest.skipUnless(sys.platform == "linux" and os.environ.get("DUR_TEST_MACOS_CROSS") == "1",
                         "enable the installed Intel/Arm Apple Rust targets")
    def test_cross_built_intel_macos_provider_rejects_arm_and_wrong_archive_target(self):
        target = ("--target", "macos-x64")
        arm_target = ("--target", "macos-arm64")
        archives = [self.root / name for name in ("intel.zip", "intel-2.zip")]
        pins = [self.run_tool("build", EXAMPLE / "math.dur", self.interface, "math", archive, *target)
                for archive in archives]
        self.assertEqual(pins[0], pins[1])
        self.assertEqual(archives[0].read_bytes(), archives[1].read_bytes())
        with ZipFile(archives[0]) as bundle:
            native = bundle.read("module.o")
            self.assertEqual(struct.unpack_from("<4I", native), (0xFEEDFACF, 0x01000007, 3, 1))
            self.assertEqual(json.loads(bundle.read("receipt.json"))["target"], "macos-x64")
            intel = self.root / "provider-x64.o"
            intel.write_bytes(native)
        inspected = subprocess.check_output([sys.executable, TOOL, "inspect", self.interface, "math",
                                             archives[0], *target, "--artifact-pin", pins[0],
                                             "--compiler", self.compiler], env=dict(os.environ, PATH=""), timeout=30)
        self.assertEqual(json.loads(inspected)["object_pin"], "sha256:" + hashlib.sha256(native).hexdigest())
        arm_archive = self.root / "different-arm.zip"
        self.run_tool("build", EXAMPLE / "math.dur", self.interface, "math", arm_archive, *arm_target)
        with ZipFile(arm_archive) as bundle:
            arm = self.root / "provider-arm64.o"
            arm.write_bytes(bundle.read("module.o"))
        for raw, expected_target in ((intel, arm_target), (arm, target)):
            rejected = subprocess.run([self.compiler, "verify-interface-object", *expected_target, self.interface,
                                       "math", raw], capture_output=True, text=True, timeout=30)
            self.assertNotEqual(rejected.returncode, 0)
            self.assertIn("requested macOS target", rejected.stderr)
        self.run_tool("inspect", self.interface, "math", archives[0], *arm_target, "--artifact-pin", pins[0],
                      error="provider receipt does not match target")

    def native_macos_provider(self, target, architecture, cpu, subtype):
        self.assertEqual(os.uname().machine, architecture)
        with Path(self.compiler).open("rb") as file:
            host_header = file.read(32)
        self.assertEqual(struct.unpack_from("<4I", host_header), (0xFEEDFACF, cpu, subtype, 2))
        descriptors = []
        for module in ("math", "scale"):
            provider = self.root / (module + ".dur")
            provider.write_bytes((EXAMPLE / (module + ".dur")).read_bytes())
            expected = EXAMPLE / (module + ".duri")
            archive = self.root / (module + "-mac.zip")
            pin = self.run_tool("build", provider, expected, "calc", archive)
            provider.unlink()
            with ZipFile(archive) as bundle:
                self.assertEqual(struct.unpack_from("<4I", bundle.read("module.o")), (0xFEEDFACF, cpu, subtype, 1))
                self.assertEqual(json.loads(bundle.read("receipt.json"))["target"], target)
            descriptors.extend(("--provider", expected, "calc", archive, pin))
            proof = json.loads(self.run_tool("inspect", expected, "calc", archive, "--target", target,
                                            "--artifact-pin", pin))
            self.assertEqual(proof["artifact_pin"], pin)
        source = self.root / "main.dur"
        source.write_bytes((EXAMPLE / "main-many.dur").read_bytes())
        binary = self.root / "dur-mac-app"
        proof = json.loads(self.run_tool("link-dur-many", source, binary, *descriptors))
        self.assertEqual(proof["target"], target)
        data = binary.read_bytes()
        self.assertEqual(struct.unpack_from("<4I", data), (0xFEEDFACF, cpu, subtype, 2))
        self.assertEqual(proof["binary_pin"], "sha256:" + hashlib.sha256(data).hexdigest())
        self.assertEqual(subprocess.check_output([binary], timeout=30), b"42\n")
        exports = {name for row in proof["providers"] for name in row["exports"]}
        self.assertEqual(len(exports), 3)
        listing = subprocess.check_output(["nm", "-g", "-U", "-P", binary], text=True, timeout=30)
        self.assertEqual(exports, {row.split()[0][1:] for row in listing.splitlines()
                                   if row.startswith("_dur_provider_v1_")})

    @unittest.skipUnless(MAC and HOST_ARCH == "arm64", "requires native Apple Silicon macOS and Xcode tools")
    def test_native_macos_arm64_provider_links_and_runs_real_dur(self):
        self.native_macos_provider("macos-arm64", "arm64", 0x0100000C, 0)
        print("Native Apple Silicon: arm64 Mach-O executable, two providers, direct DUR result 42")

    @unittest.skipUnless(MAC and HOST_ARCH == "x86_64", "requires native Intel macOS and Xcode tools")
    def test_native_macos_x64_provider_links_and_runs_real_dur(self):
        self.native_macos_provider("macos-x64", "x86_64", 0x01000007, 3)
        print("Native Intel macOS: x86-64 Mach-O executable, two providers, direct DUR result 42")

    @unittest.skipUnless(sys.platform == "linux" and os.environ.get("DUR_TEST_MSVC_CROSS") == "1",
                         "enable the installed MSVC Rust target to verify genuine cross-built COFF")
    def test_cross_built_msvc_provider_checks_coff_symbols_and_real_relocations(self):
        target = ("--target", "windows-x64-msvc")
        provider = self.root / "provider.dur"
        branchy = "".join(f"if(out=={i}){{out+=2;}}" for i in range(1, 28))
        provider.write_text("module lib.math; int helper(int v){ mut int out=v; "
                            + branchy + "return out; } pub pure int answer(int value,bool enabled){ "
                            "if(enabled){return helper(value)+helper(value-1);}return 0;}")
        archives = [self.root / name for name in ("provider-coff.zip", "provider-coff-again.zip")]
        pins = [self.run_tool("build", provider, self.interface, "math", archive, *target)
                for archive in archives]
        self.assertEqual(pins[0], pins[1])
        self.assertEqual(archives[0].read_bytes(), archives[1].read_bytes())
        with ZipFile(archives[0]) as bundle:
            native = bundle.read("module.o")
            machine, nsections, timestamp, symbols_at, symbols, optional, flags = struct.unpack_from("<HHIIIHH", native)
            self.assertEqual((machine, timestamp, optional, flags), (0x8664, 0, 0, 0))
            self.assertEqual(json.loads(bundle.read("receipt.json"))["target"], "windows-x64-msvc")
        inspected = subprocess.check_output([sys.executable, TOOL, "inspect", self.interface, "math", archives[0],
                                             *target, "--artifact-pin", pins[0], "--compiler", self.compiler],
                                            env=dict(os.environ, PATH=""), timeout=30)
        self.assertEqual(json.loads(inspected)["object_pin"], "sha256:" + hashlib.sha256(native).hexdigest())
        first_relocs = [offset for i in range(nsections)
                        for offset, count in [struct.unpack_from("<IxxxxH", native, 20 + i * 40 + 24)]
                        if count]
        self.assertTrue(first_relocs, "the real LLVM provider must retain relocation records")
        symbol = 0
        while symbol < symbols and native[symbols_at + 18 * symbol + 16] != 2:
            symbol += 1 + native[symbols_at + 18 * symbol + 17]
        self.assertLess(symbol, symbols)

        for fmt, offset, number, diagnostic in [
            ("<H", 0, 0xAA64, "AMD64 COFF"),
            ("<h", symbols_at + 18 * symbol + 12, 0, "undefined symbol"),
            ("<H", first_relocs[0] + 8, 0xFFFF, "unsupported COFF provider relocation kind"),
            ("<I", first_relocs[0] + 4, symbols, "relocation outside"),
            ("<I", first_relocs[0], 0xFFFFFFFF, "relocation outside"),
        ]:
            altered = bytearray(native)
            struct.pack_into(fmt, altered, offset, number)
            obj = self.root / "mutation.obj"
            obj.write_bytes(altered)
            failed = subprocess.run([self.compiler, "verify-interface-object", *target, self.interface, "math", obj],
                                    capture_output=True, text=True, timeout=30)
            self.assertNotEqual(failed.returncode, 0)
            self.assertIn(diagnostic, failed.stderr)
        self.run_tool("link-dur", self.interface, "math", archives[0], EXAMPLE / "main.dur",
                      self.root / "not-linked.exe", *target, "--artifact-pin", pins[0],
                      error="requires native Windows x64")
        self.assertFalse((self.root / "not-linked.exe").exists())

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


@unittest.skipUnless(sys.platform == "win32" and HOST_ARCH in ("AMD64", "x86_64") and COMPILER,
                     "requires native Windows x64 MSVC and DUR_TEST_COMPILER")
class WindowsProviderObjects(unittest.TestCase):
    def test_native_msvc_x64_provider_links_and_runs_real_dur(self):
        compiler = str(Path(COMPILER).resolve())
        target = "windows-x64-msvc"
        self.assertEqual(os.environ.get("VSCMD_ARG_TGT_ARCH", "").lower(), "x64")

        def run(*args, expected_error=None):
            value = subprocess.run([sys.executable, TOOL, *args, "--compiler", compiler],
                                   capture_output=True, text=True, timeout=220)
            if expected_error is None:
                self.assertEqual(value.returncode, 0, value.stderr)
            else:
                self.assertNotEqual(value.returncode, 0, value.stdout)
                self.assertIn(expected_error, value.stderr)
            return value.stdout.strip()

        def pe_machine(path):
            binary = Path(path).read_bytes()
            self.assertEqual(binary[:2], b"MZ")
            at = struct.unpack_from("<I", binary, 60)[0]
            self.assertEqual(binary[at:at+4], b"PE\0\0")
            self.assertEqual(struct.unpack_from("<H", binary, at + 24)[0], 0x20B)
            return struct.unpack_from("<H", binary, at + 4)[0]

        self.assertEqual(pe_machine(compiler), 0x8664)
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            provider = root / "provider.dur"
            provider.write_bytes(b"module lib.math; pub pure int answer(int divisor,bool enabled){"
                                 b"if(enabled){return 252/divisor;}return 0;}")
            contract = EXAMPLE / "math.duri"
            archive = root / "provider.zip"
            pin = run("build", provider, contract, "math", archive)
            provider.unlink()
            with ZipFile(archive) as bundle:
                native = bundle.read("module.o")
                self.assertEqual(struct.unpack_from("<H", native)[0], 0x8664)
                self.assertEqual(json.loads(bundle.read("receipt.json"))["target"], target)
            proof = json.loads(run("inspect", contract, "math", archive, "--target", target, "--artifact-pin", pin))
            self.assertEqual(proof["object_pin"], "sha256:" + hashlib.sha256(native).hexdigest())
            entry = root / "main.dur"
            entry.write_bytes(b"module app scoped; import lib.math; pure int main(){return lib.math.answer(6,true);}")
            program = root / "app.exe"
            run("link-dur", contract, "math", archive, entry, program, "--artifact-pin", pin)
            self.assertEqual(pe_machine(program), 0x8664)
            self.assertEqual(subprocess.check_output([program], text=True, timeout=30).strip(), "42")
            entry.write_bytes(entry.read_bytes().replace(b"answer(6,true)", b"answer(0,true)"))
            trap = root / "trap.exe"
            run("link-dur", contract, "math", archive, entry, trap, "--artifact-pin", pin)
            failed = subprocess.run([trap], capture_output=True, text=True, timeout=30)
            self.assertEqual(failed.returncode, 1)
            self.assertEqual(failed.stdout, "")
            self.assertIn("provider trap: arithmetic", failed.stderr)
            absent = root / "not-linked.exe"
            run("link-dur", contract, "math", archive, entry, absent, "--artifact-pin", "sha256:"+"0"*64,
                expected_error="provider artifact pin mismatch")
            self.assertFalse(absent.exists())
            # Also observe the error of the public CLI wrapper on native
            # Windows; the direct PE process above has no wrapper suffix.
            controlled = root / "controlled.dur"
            controlled.write_bytes(b"int main(){return 1/0;}")
            failure = subprocess.run([compiler, "run", str(controlled)],
                                     capture_output=True, text=True, timeout=60)
            self.assertEqual(failure.returncode, 1)
            self.assertEqual(failure.stdout, "")
            self.assertEqual(failure.stderr.splitlines(), [
                "DUR: arithmetic trap: division by zero",
                "DUR Next: program failed (exit status: 1)",
            ])
        print("Native MSVC x64: COFF provider and AMD64 PE32+ executable, direct DUR result 42")


if __name__ == "__main__":
    if os.environ.get("DUR_TEST_REQUIRE_NATIVE_ARM64") == "1":
        if not (SUPPORTED and HOST_ARCH == "aarch64" and COMPILER
                and Path(COMPILER).is_file() and shutil.which("nm")):
            sys.exit("required native Linux AArch64 GNU provider lane is unavailable")
    if os.environ.get("DUR_TEST_REQUIRE_NATIVE_MACOS_ARM64") == "1":
        if not (SUPPORTED and MAC and HOST_ARCH == "arm64" and COMPILER
                and Path(COMPILER).is_file() and shutil.which("nm")):
            sys.exit("required native Apple Silicon macOS provider lane is unavailable")
    if os.environ.get("DUR_TEST_REQUIRE_NATIVE_MACOS_X64") == "1":
        if not (SUPPORTED and MAC and HOST_ARCH == "x86_64" and COMPILER
                and Path(COMPILER).is_file() and shutil.which("nm")):
            sys.exit("required native Intel macOS provider lane is unavailable")
    if os.environ.get("DUR_TEST_REQUIRE_NATIVE_MSVC_X64") == "1":
        if not (sys.platform == "win32" and HOST_ARCH in ("AMD64", "x86_64")
                and COMPILER and Path(COMPILER).is_file()
                and os.environ.get("VSCMD_ARG_TGT_ARCH", "").lower() == "x64"):
            sys.exit("required native Windows x64 MSVC provider lane is unavailable")
    unittest.main(verbosity=2)
