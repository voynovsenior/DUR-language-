"""CLI tests: python3 tools/workspace/test_workspace.py [DUR_TEST_COMPILER=... via env]."""
import base64
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from zipfile import ZIP_STORED, ZipFile

TOOL = Path(__file__).with_name("dur_workspace.py").resolve()
EXAMPLE = TOOL.parents[2] / "examples/workspace214"


class WorkspaceTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / "workspace"
        shutil.copytree(EXAMPLE, self.root)

    def invoke(self, action, *extra, error=None, env=None):
        p = subprocess.run([sys.executable, str(TOOL), action, str(self.root), *extra],
                           capture_output=True, text=True, timeout=190, env=env)
        if error is None:
            self.assertEqual(p.returncode, 0, p.stderr)
        else:
            self.assertNotEqual(p.returncode, 0)
            self.assertIn(error, p.stderr)
            self.assertNotIn("Traceback", p.stderr)
        return p.stdout.strip()

    def config(self, edit):
        path = self.root / "dur.workspace.json"
        cfg = json.loads(path.read_text())
        edit(cfg)
        path.write_text(json.dumps(cfg), encoding="utf-8")

    def test_verify_then_order_and_relocation_independent_lock(self):
        initial = (self.root / "dur.lock").read_bytes()
        self.assertEqual(self.invoke("verify"), "verified")
        self.config(lambda c: c.update(packages=dict(reversed(list(c["packages"].items())))))
        self.invoke("lock")
        self.assertEqual(initial, (self.root / "dur.lock").read_bytes())

    def test_stale_transitive_data_and_manifest_block_even_check(self):
        for path in ["base/lib.dur", "calc/dur.project"]:
            f = self.root / path
            f.write_bytes(f.read_bytes() + b"\n")
            self.invoke("check", "--compiler", "no_such_compiler_dur", error="dur.lock is stale")
            self.invoke("lock")
            self.invoke("verify")

    def test_missing_and_modified_lock(self):
        path = self.root / "dur.lock"
        path.unlink()
        self.invoke("verify", error="dur.lock")
        self.assertFalse(path.exists())
        self.invoke("lock")
        path.write_text("{}\n")
        self.invoke("verify", error="dur.lock is stale")

    def test_diamond_shared_local_dependency_and_pinned_conflict(self):
        other = self.root / "other"
        other.mkdir()
        (other / "dur.project").write_text("name=other\nversion=1.0.0\nentry=lib.dur\n")
        (other / "lib.dur").write_text("import vendor.base.lib; int plus_one() { return workspace_major() + 1; }")
        (self.root / "app/main.dur").write_text("import vendor.calc.lib; import vendor.other.lib; int main() { return workspace_release() + plus_one(); }")
        def diamond(cfg):
            cfg["packages"]["other"] = dict(path="other", version="1.0.0",
                                             sources=["lib.dur"], dependencies={"base": "1.0.0"})
            cfg["packages"]["app"]["dependencies"]["other"] = "1.0.0"
        self.config(diamond)
        self.invoke("lock")
        self.invoke("verify")
        if "DUR_TEST_COMPILER" in os.environ:
            self.assertEqual(self.invoke("run", "--compiler", os.environ["DUR_TEST_COMPILER"]), "217")
        self.config(lambda c: c["packages"]["other"]["dependencies"].update(base="0.9.9"))
        self.invoke("lock", error="version conflict: other -> base")

    def test_unknown_dependency_version_and_cycle(self):
        self.config(lambda c: c["packages"]["calc"]["dependencies"].update(base="0.9.9"))
        self.invoke("lock", error="version conflict")
        self.config(lambda c: c["packages"]["calc"]["dependencies"].update(base="1.0.0"))
        self.config(lambda c: c["packages"]["base"]["dependencies"].update(app="2.1.4"))
        self.invoke("lock", error="app -> calc -> base -> app")
        self.config(lambda c: c["packages"]["base"].update(dependencies={"other": "1.0.0"}))
        self.invoke("lock", error="missing dependency")

    def test_unknown_unreachable_and_duplicate_json(self):
        self.config(lambda c: c["packages"]["calc"]["dependencies"].clear())
        self.invoke("lock", error="unreachable")
        cfg = self.root / "dur.workspace.json"
        cfg.write_bytes(b'{"root":"a","root":"b"}')
        self.invoke("lock", error="duplicate JSON key")
        cfg.write_bytes(b'[]')
        self.invoke("lock", error="invalid fields")

    def test_identity_entry_and_fields(self):
        manifest = self.root / "calc/dur.project"
        for text, error in [
            ("name=other\nversion=1.0.0\nentry=lib.dur", "identity/version mismatch"),
            ("name=calc\nversion=1.0.0\nentry=not_declared.dur", "entry missing"),
            ("name=calc\nversion=1.0.0\nentry=lib.dur\nscript=foo", "invalid fields"),
        ]:
            manifest.write_text(text)
            self.invoke("lock", error=error)

    def test_lock_agrees_with_compiler_on_manifest_edge_space(self):
        manifest = self.root / "app/dur.project"
        original = manifest.read_bytes()
        manifest.write_bytes(b"\v" + original)
        self.invoke("lock", error="invalid fields")
        manifest.write_bytes(b"\f" + original)
        self.invoke("lock")
        if "DUR_TEST_COMPILER" in os.environ:
            self.assertEqual(self.invoke("check", "--compiler", os.environ["DUR_TEST_COMPILER"]), "OK")

    def test_refuse_source_traversal_devices_reserved_duplicate_and_oversize(self):
        for path, error in [("../other.dur", "nonportable"), ("lib.dur", "duplicate source"),
                            ("con.dur", "nonportable"), ("bad\\other.dur", "nonportable"),
                            ("vendor/base/lib.dur", "vendor is reserved")]:
            self.config(lambda c: c["packages"]["base"].update(sources=["lib.dur", path]))
            self.invoke("lock", error=error)
        self.config(lambda c: c["packages"]["base"].update(sources=["lib.dur"]))
        (self.root / "base/lib.dur").write_bytes(b"\n" * 65537)
        self.invoke("lock", error="file too large")

    def test_overlapping_package_dir(self):
        self.config(lambda c: c["packages"]["base"].update(path="app"))
        self.invoke("lock", error="overlapping")

    @unittest.skipIf(os.name == "nt", "Windows symlink privileges vary")
    def test_reject_referenced_symlink_and_lock_destination(self):
        lib = self.root / "base/lib.dur"
        lib.unlink()
        lib.symlink_to(self.root / "calc/lib.dur")
        self.invoke("lock", error="links/reparse")
        lib.unlink()
        shutil.copyfile(EXAMPLE / "base/lib.dur", lib)
        lock = self.root / "dur.lock"
        lock.unlink()
        lock.symlink_to(self.root / "calc/lib.dur")
        self.invoke("lock", error="links/reparse")

    def test_bundle_relocates_exact_workspace_without_unlisted_files(self):
        (self.root / "app/not_listed.dur").write_text("int secret() { return 1; }")
        (self.root / "private.txt").write_text("not a dependency")
        first = Path(self.temp.name) / "one.zip"
        second = Path(self.temp.name) / "two.ZIP"
        self.assertEqual(self.invoke("bundle", str(first)), "bundled")
        self.config(lambda c: c.update(packages=dict(reversed(list(c["packages"].items())))))
        self.assertEqual(self.invoke("bundle", str(second)), "bundled")
        self.assertEqual(first.read_bytes(), second.read_bytes())
        unpacked = Path(self.temp.name) / "relocated"
        with ZipFile(first) as bundle:
            expected = {"dur.lock", "dur.workspace.json", "app/dur.project", "app/main.dur",
                        "base/dur.project", "base/lib.dur", "calc/dur.project", "calc/lib.dur"}
            entries = bundle.infolist()
            self.assertEqual(bundle.namelist(), sorted(expected))
            self.assertTrue(all(x.compress_type == ZIP_STORED and x.date_time == (1980, 1, 1, 0, 0, 0)
                                for x in entries))
            bundle.extractall(unpacked)
        self.root = unpacked
        self.assertEqual(self.invoke("verify"), "verified")
        if "DUR_TEST_COMPILER" in os.environ:
            self.assertEqual(self.invoke("check", "--compiler", os.environ["DUR_TEST_COMPILER"]), "OK")
            self.assertEqual(self.invoke("run", "--compiler", os.environ["DUR_TEST_COMPILER"]), "214")

    def test_bundle_refuses_stale_and_existing_destinations(self):
        out = Path(self.temp.name) / "existing.zip"
        out.write_bytes(b"retain me")
        self.invoke("bundle", str(out), error="already exists")
        self.assertEqual(out.read_bytes(), b"retain me")
        bad = Path(self.temp.name) / "not_zip"
        self.invoke("bundle", str(bad), error="must end in .zip")
        self.assertFalse(bad.exists())
        source = self.root / "app/main.dur"
        source.write_bytes(source.read_bytes() + b"\n")
        absent = Path(self.temp.name) / "stale.zip"
        self.invoke("bundle", str(absent), error="dur.lock is stale")
        self.assertFalse(absent.exists())
        self.assertFalse(list(Path(self.temp.name).glob(".dur-bundle-*")))

    def pin_package(self, name):
        cache = self.root / ".dur-cache"
        cache.mkdir(exist_ok=True)
        pin = self.invoke("cache-package", name, str(cache))
        version = json.loads((self.root / "dur.workspace.json").read_text())["packages"][name]["version"]
        def replace(cfg):
            cfg["format"] = 2
            cfg["packages"][name] = {"version": version, "pin": pin}
        self.config(replace)
        shutil.rmtree(self.root / name)
        self.invoke("lock")
        return cache / (pin.split(":")[1] + ".json"), pin

    def test_external_transitive_sources_are_offline_portable_and_canonical(self):
        cache, base_pin = self.pin_package("base")
        _, calc_pin = self.pin_package("calc")
        lock = json.loads((self.root / "dur.lock").read_text())
        self.assertEqual(lock["format"], 2)
        self.assertEqual(lock["packages"]["base"]["pin"], base_pin)
        self.assertEqual(lock["packages"]["calc"]["dependencies"], {"base": "1.0.0"})
        self.assertEqual(self.invoke("cache-package", "calc", str(cache.parent)), calc_pin)
        self.assertEqual(self.invoke("verify"), "verified")
        if "DUR_TEST_COMPILER" in os.environ:
            self.assertEqual(self.invoke("check", "--compiler", os.environ["DUR_TEST_COMPILER"]), "OK")
            self.assertEqual(self.invoke("run", "--compiler", os.environ["DUR_TEST_COMPILER"]), "214")
        first, second = [Path(self.temp.name) / n for n in ("pinned.zip", "relocated.zip")]
        self.invoke("bundle", str(first))
        with ZipFile(first) as archive:
            self.assertIn(".dur-cache/" + cache.name, archive.namelist())
            self.assertNotIn("base/lib.dur", archive.namelist())
            self.root = Path(self.temp.name) / "offline-relocated"
            archive.extractall(self.root)
        self.assertEqual(self.invoke("verify"), "verified")
        self.invoke("bundle", str(second))
        self.assertEqual(first.read_bytes(), second.read_bytes())

    def test_pins_never_fall_back_to_local_update_or_overwrite(self):
        cache, pin = self.pin_package("base")
        original = cache.read_bytes()
        (self.root / "base").mkdir()
        cache.unlink()
        self.invoke("lock", error=cache.name)
        cache.write_bytes(original + b" ")
        self.invoke("verify", error="source pin mismatch")
        self.invoke("lock", error="source pin mismatch")
        self.assertEqual(json.loads((self.root / "dur.lock").read_text())["packages"]["base"]["pin"], pin)
        cache.write_bytes(original)
        self.config(lambda c: c["packages"]["base"].update(pin="sha256:../x"))
        self.invoke("lock", error="exact lowercase")
        self.config(lambda c: c["packages"]["base"].update(pin=pin, path="base"))
        self.invoke("lock", error="invalid fields")
        self.config(lambda c: c["packages"]["base"].pop("path"))
        self.config(lambda c: c.update(format=1))
        self.invoke("lock", error="invalid fields")

    def test_external_object_identity_members_graph_and_no_clobber(self):
        cache, pin = self.pin_package("base")
        valid = json.loads(cache.read_bytes())
        def attempt(edit, error):
            obj = json.loads(json.dumps(valid))
            edit(obj)
            data = (json.dumps(obj, sort_keys=True, separators=(",", ":")) + "\n").encode()
            h = hashlib.sha256(data).hexdigest()
            (cache.parent / (h + ".json")).write_bytes(data)
            self.config(lambda c: c["packages"]["base"].update(pin="sha256:" + h))
            self.invoke("lock", error=error)
        attempt(lambda o: o.update(name="calc"), "identity/version mismatch")
        attempt(lambda o: o.update(version="2.0.0"), "identity/version mismatch")
        attempt(lambda o: o["sources"].update({"../lib.dur": ""}), "nonportable")
        attempt(lambda o: o["sources"].update({"other.dur": "////"}), "utf-8")
        attempt(lambda o: o["sources"].update({"other.dur": "/x=="}), "noncanonical")
        attempt(lambda o: o["sources"].update({"other.dur": base64.b64encode(b"a" * 65537).decode()}), "oversize")
        attempt(lambda o: o["dependencies"].update(calc="1.0.0"), "dependency cycle")
        self.config(lambda c: c["packages"]["base"].update(pin=pin))
        bad_cache = Path(self.temp.name) / "other-cache"
        bad_cache.mkdir()
        (bad_cache / cache.name).write_bytes(b"keep")
        self.invoke("cache-package", "base", str(bad_cache), error="existing cache object differs")
        self.assertEqual((bad_cache / cache.name).read_bytes(), b"keep")

    def test_cache_publication_requires_a_valid_lock_and_root_is_local(self):
        cache = self.root / ".dur-cache"
        cache.mkdir()
        self.invoke("cache-package", "unused", str(cache), error="unknown package")
        app_pin = self.invoke("cache-package", "app", str(cache))
        (self.root / "app/main.dur").write_bytes(b"")
        self.invoke("cache-package", "base", str(cache), error="dur.lock is stale")
        self.assertEqual(len(list(cache.iterdir())), 1)
        self.config(lambda c: c.update(format=2))
        self.config(lambda c: c["packages"].update(app={"pin": app_pin, "version": "2.1.4"}))
        self.invoke("lock", error="root must be local")

    def migrate_scoped(self):
        self.config(lambda c: c.update(format=3))
        (self.root / "app/main.dur").write_bytes(
            b"module app scoped; import vendor.calc.lib; "
            b"int main(){return vendor.calc.lib.workspace_release();}\n")
        (self.root / "calc/lib.dur").write_bytes(
            b"module vendor.calc.lib; import vendor.base.lib; "
            b"pub int workspace_release(){return vendor.base.lib.workspace_major()*100+14;}\n")
        (self.root / "base/lib.dur").write_bytes(
            b"module vendor.base.lib; pub int workspace_major(){return 2;}\n")
        self.invoke("lock")

    def test_strict_workspace_rejects_compiler_without_admission_protocol(self):
        self.migrate_scoped()
        self.assertEqual(self.invoke("verify"), "verified")
        self.invoke("check", "--compiler", sys.executable, error="does not support locked workspace imports")

    @unittest.skipUnless(os.environ.get("DUR_TEST_COMPILER"), "set DUR_TEST_COMPILER for compiler e2e")
    def test_strict_workspace_imports_enforce_actual_direct_edges(self):
        compiler = os.environ["DUR_TEST_COMPILER"]
        self.migrate_scoped()
        self.pin_package("base")
        # pin_package creates a format 2 lock, so explicitly retain strict format 3.
        self.config(lambda c: c.update(format=3))
        self.invoke("lock")
        self.assertEqual(self.invoke("run", "--compiler", compiler), "214")
        main = self.root / "app/main.dur"
        original = main.read_bytes()
        main.write_bytes(original.replace(b"return vendor.calc.lib.workspace_release()", b"return vendor.base.lib.workspace_major()"))
        self.invoke("lock")
        self.invoke("check", "--compiler", compiler, error="vendor.base.lib")
        # calc has already visited base by the time app's second import is checked.
        main.write_bytes(original.replace(b"import vendor.calc.lib;", b"import vendor.calc.lib; import vendor.base.lib;"))
        self.invoke("lock")
        self.invoke("check", "--compiler", compiler, error="app -> base")
        self.config(lambda c: c["packages"]["app"]["dependencies"].update(base="1.0.0"))
        self.invoke("lock")
        self.assertEqual(self.invoke("check", "--compiler", compiler), "OK")
        main.write_bytes(main.read_bytes().replace(b"import vendor.base", b"import Vendor.base"))
        self.invoke("lock")
        self.invoke("check", "--compiler", compiler, error="lowercase portable identifiers")
        main.write_bytes(original.replace(b"module app scoped; ", b""))
        self.invoke("lock")
        self.invoke("check", "--compiler", compiler, error="require a scoped entry module")

    @unittest.skipUnless(os.environ.get("DUR_TEST_COMPILER"), "set DUR_TEST_COMPILER for compiler e2e")
    def test_strict_workspace_bundle_recreates_edges_and_pinned_build_enforces_them(self):
        compiler = Path(os.environ["DUR_TEST_COMPILER"]).resolve()
        self.migrate_scoped()
        archive = self.root.parent / "strict.zip"
        self.invoke("bundle", str(archive))
        self.root = self.root.parent / "strict-relocated"
        with ZipFile(archive) as bundle:
            self.assertNotIn("dur.imports.v1", bundle.namelist())
            bundle.extractall(self.root)
        artifact = self.root.parent / "strict-build.zip"
        valid_lock = self.digest_pin(self.root / "dur.lock")
        compiler_pin = self.digest_pin(compiler)
        args = ("--compiler", str(compiler), "--compiler-pin", compiler_pin)
        artifact_pin = self.invoke("build-pinned", str(artifact), *args, "--lock-pin", valid_lock)
        self.assertEqual(self.invoke("verify-build", str(artifact), "--compiler-pin", compiler_pin,
                                     "--lock-pin", valid_lock, "--artifact-pin", artifact_pin),
                         "verified native artifact")
        main = self.root / "app/main.dur"
        main.write_bytes(main.read_bytes().replace(b"import vendor.calc.lib;", b"import vendor.calc.lib; import vendor.base.lib;"))
        self.invoke("lock")
        absent = self.root.parent / "should-not-build.zip"
        self.invoke("build-pinned", str(absent), *args, "--lock-pin", self.digest_pin(self.root / "dur.lock"),
                    error="app -> base")
        self.assertFalse(absent.exists())

    @staticmethod
    def digest_pin(path):
        return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()

    @unittest.skipUnless(os.environ.get("DUR_TEST_COMPILER"), "set DUR_TEST_COMPILER for compiler e2e")
    def test_build_and_verify_real_artifact_from_v2_pinned_dependencies(self):
        compiler = Path(os.environ["DUR_TEST_COMPILER"]).resolve()
        self.pin_package("base")
        self.pin_package("calc")
        lock = self.root / "dur.lock"
        lock_pin, compiler_pin = self.digest_pin(lock), self.digest_pin(compiler)
        args = ("--lock-pin", lock_pin, "--compiler-pin", compiler_pin)
        artifact = self.root.parent / "artifact with spaces.zip"
        archive_pin = self.invoke("build-pinned", str(artifact), "--compiler", str(compiler), *args)
        self.assertEqual(archive_pin, self.digest_pin(artifact))
        program_name = "program.exe" if os.name == "nt" else "program"
        with ZipFile(artifact) as bundle:
            names = ["dur.build.json", "dur.lock", program_name]
            self.assertEqual(bundle.namelist(), names)
            self.assertEqual(bundle.read("dur.lock"), lock.read_bytes())
            program = self.root.parent / program_name
            program.write_bytes(bundle.read(program_name))
            program.chmod(0o700)
            receipt = json.loads(bundle.read("dur.build.json"))
            self.assertEqual(receipt["profile"], "deterministic-native-speed")
            self.assertEqual(receipt["compiler_pin"], compiler_pin)
            self.assertEqual(receipt["lock_pin"], lock_pin)
            self.assertEqual(receipt["program"], {"bytes": program.stat().st_size,
                                                 "path": program_name, "pin": self.digest_pin(program)})
        self.assertEqual(subprocess.check_output([program], text=True, timeout=30).strip(), "214")
        verify = ("--artifact-pin", archive_pin, *args)
        self.assertEqual(self.invoke("verify-build", str(artifact), *verify,
                                     env=dict(os.environ, PATH="")), "verified native artifact")
        self.invoke("build-pinned", str(artifact), "--compiler", str(compiler), *args, error="already exists")
        self.assertEqual(self.digest_pin(artifact), archive_pin)
        self.invoke("verify-build", str(artifact), "--artifact-pin", "sha256:" + "0" * 64, *args,
                    error="artifact pin mismatch")
        self.invoke("verify-build", str(artifact), "--artifact-pin", archive_pin, "--lock-pin", lock_pin,
                    "--compiler-pin", "sha256:" + "0" * 64, error="receipt mismatch")
        wrong = self.root.parent / "wrong receipt.zip"
        with ZipFile(artifact) as original, ZipFile(wrong, "x") as altered:
            for info in original.infolist():
                altered.writestr(info, b"{}\n" if info.filename == "dur.build.json" else original.read(info))
        self.invoke("verify-build", str(wrong), "--artifact-pin", self.digest_pin(wrong), *args,
                    error="receipt mismatch")
        appended = self.root.parent / "appended.zip"
        appended.write_bytes(artifact.read_bytes() + b"\x00")
        self.invoke("verify-build", str(appended), "--artifact-pin", self.digest_pin(appended), *args,
                    error="invalid artifact ZIP directory")

    def test_build_pin_mismatch_precedes_execution_or_publication(self):
        compiler = self.root.parent / "untrusted executable"
        compiler.write_bytes(b"not an executable")
        lock_pin = self.digest_pin(self.root / "dur.lock")
        fake = "sha256:" + "0" * 64
        output = self.root.parent / "mismatch.zip"
        self.invoke("build-pinned", str(output), "--compiler", str(compiler), "--compiler-pin", fake,
                    "--lock-pin", fake, error="lock pin mismatch")
        self.invoke("build-pinned", str(output), "--compiler", str(compiler), "--compiler-pin", fake,
                    "--lock-pin", lock_pin, error="compiler pin mismatch")
        self.assertFalse(output.exists())

    @unittest.skipUnless(os.environ.get("DUR_TEST_COMPILER"), "set DUR_TEST_COMPILER for compiler e2e")
    def test_native_build_failure_has_no_artifact_even_with_exact_pins(self):
        compiler = Path(os.environ["DUR_TEST_COMPILER"]).resolve()
        (self.root / "app/main.dur").write_bytes(b'int main(){return print_text("non-deterministic profile");}')
        self.invoke("lock")
        output = self.root.parent / "not-built.zip"
        self.invoke("build-pinned", str(output), "--compiler", str(compiler),
                    "--compiler-pin", self.digest_pin(compiler), "--lock-pin",
                    self.digest_pin(self.root / "dur.lock"), error="pinned deterministic native package build failed")
        self.assertFalse(output.exists())

    @unittest.skipUnless(os.environ.get("DUR_TEST_COMPILER"), "set DUR_TEST_COMPILER for compiler e2e")
    def test_check_build_run_real_compiler_and_exclude_unlisted_files(self):
        compiler = os.environ["DUR_TEST_COMPILER"]
        self.assertEqual(self.invoke("check", "--compiler", compiler), "OK")
        self.assertEqual(self.invoke("run", "--compiler", compiler), "214")
        out = Path(self.temp.name) / ("program.exe" if os.name == "nt" else "program")
        self.invoke("build", str(out), "--compiler", compiler)
        self.assertEqual(subprocess.check_output([out], text=True, timeout=30).strip(), "214")
        (self.root / "app/main.dur").write_text("import hidden; int main() { return hidden_answer(); }")
        (self.root / "app/hidden.dur").write_text("int hidden_answer() { return 1; }")
        self.invoke("lock")
        self.invoke("check", "--compiler", compiler, error="hidden")


if __name__ == "__main__":
    unittest.main(verbosity=2)
