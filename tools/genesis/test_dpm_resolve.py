"""Metadata-only adapter qualification; no dependency code is executed."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from dpm_resolve import FORMAT, envelope, seed_demo
from dur_workspace import canonical, pin_bytes, snapshot, source_object

SCRIPT = Path(__file__).with_name("dpm_resolve.py").resolve()


class OfflineDpm(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="genesis dpm tests ")
        self.workspace = Path(self.tmp.name) / "registry"
        self.pin = seed_demo(self.workspace)
        self.req = self.workspace / "requirements.json"
        self.index = self.workspace / "index.json"
        self.out = Path(self.tmp.name) / "dependency lock.json"

    def tearDown(self):
        self.tmp.cleanup()

    def command(self, action, path=None, pin=None):
        args = [sys.executable, SCRIPT, action, self.workspace,
                "--requirements", self.req, "--index", self.index,
                "--index-pin", pin or self.pin]
        if path is not None:
            args += ["--out" if action == "resolve" else "--lock", path]
        return subprocess.run(args, capture_output=True, timeout=30)

    def test_seed_cli_and_no_clobber(self):
        other = Path(self.tmp.name) / "a separate demo"
        run = subprocess.run([sys.executable, SCRIPT, "seed-demo", other],
                             capture_output=True, timeout=30)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(run.stdout.decode().strip(), self.pin)
        self.assertEqual((other / "index.json").read_bytes(), self.index.read_bytes())
        again = subprocess.run([sys.executable, SCRIPT, "seed-demo", other],
                               capture_output=True, timeout=30)
        self.assertEqual(again.returncode, 1)
        self.assertEqual((other / "index.json").read_bytes(), self.index.read_bytes())

    def test_deterministic_resolution_and_existing_workspace_lock(self):
        before = {p.relative_to(self.workspace): p.read_bytes()
                  for p in self.workspace.rglob("*") if p.is_file()}
        # Resolving cannot start a compiler, dependency process, or socket.
        with patch("subprocess.Popen", side_effect=AssertionError("execution forbidden")), \
             patch("socket.socket", side_effect=AssertionError("network forbidden")):
            first = envelope(self.workspace, self.req, self.index, self.pin)
            second = envelope(self.workspace, self.req, self.index, self.pin)
        self.assertEqual(first, second)
        report = json.loads(first)
        self.assertEqual(report["format"], FORMAT)
        self.assertEqual(report["requirements_pin"], pin_bytes(self.req.read_bytes()))
        self.assertEqual(report["index_pin"], self.pin)
        self.assertEqual(report["workspace"]["format"], 3)
        self.assertEqual(report["workspace"]["packages"]["library"]["version"], "1.0.0")
        self.assertEqual(report["workspace"]["packages"]["support"]["version"], "1.0.0")
        expected, _ = snapshot(self.workspace, configuration=report["workspace"])
        self.assertEqual(report["workspace_lock"], json.loads(expected))
        self.assertEqual(report["workspace_lock_pin"], pin_bytes(expected))
        self.assertEqual(before, {p.relative_to(self.workspace): p.read_bytes()
                                 for p in self.workspace.rglob("*") if p.is_file()})
        self.assertFalse((self.workspace / "dur.lock").exists())
        self.assertFalse((self.workspace / "dur.workspace.json").exists())
        self.assertFalse((self.workspace / "vendor").exists())

    def test_cli_writes_and_verifies_exact_envelope(self):
        result = self.command("resolve", self.out)
        self.assertEqual(result.returncode, 0, result.stderr)
        initial = self.out.read_bytes()
        self.assertEqual(result.stdout.decode().strip(), pin_bytes(initial))
        verify = self.command("verify", self.out)
        self.assertEqual(verify.returncode, 0, verify.stderr)
        self.assertEqual(verify.stdout, result.stdout)
        refused = self.command("resolve", self.out)
        self.assertEqual(refused.returncode, 1)
        self.assertEqual(self.out.read_bytes(), initial)
        second = Path(self.tmp.name) / "second.json"
        self.assertEqual(self.command("resolve", second).returncode, 0)
        self.assertEqual(second.read_bytes(), initial)
        self.out.write_bytes(initial + b"\n")
        self.assertEqual(self.command("verify", self.out).returncode, 1)

    def test_tampering_and_source_change_refusal(self):
        self.assertEqual(self.command("resolve", self.out).returncode, 0)
        frozen = self.out.read_bytes()
        original_index = self.index.read_bytes()
        self.index.write_bytes(original_index + b" ")
        failed = self.command("verify", self.out)
        self.assertEqual(failed.returncode, 1)
        self.assertIn(b"index pin mismatch", failed.stderr)
        self.index.write_bytes(original_index)
        package_pin = json.loads(original_index)["packages"]["library"]["1.0.0"]
        obj = self.workspace / ".dur-cache" / (package_pin[7:] + ".json")
        original_obj = obj.read_bytes()
        obj.write_bytes(original_obj + b" ")
        failed = self.command("verify", self.out)
        self.assertEqual(failed.returncode, 1)
        self.assertIn(b"source pin mismatch", failed.stderr)
        obj.write_bytes(original_obj)
        root_source = self.workspace / "app/main.dur"
        original_source = root_source.read_bytes()
        root_source.write_bytes(original_source + b"// changed\n")
        self.assertEqual(self.command("verify", self.out).returncode, 1)
        root_source.write_bytes(original_source)
        self.req.write_bytes(self.req.read_bytes() + b" ")
        self.assertEqual(self.command("verify", self.out).returncode, 1)
        self.assertEqual(self.out.read_bytes(), frozen)

    def test_invalid_requirements_cycles_and_missing_objects(self):
        original = json.loads(self.req.read_bytes())
        bad = dict(original, dependencies={"library": "^9.0.0"})
        self.req.write_bytes(canonical(bad))
        self.assertEqual(self.command("resolve", self.out).returncode, 1)
        self.assertFalse(self.out.exists())
        self.req.write_bytes(canonical(dict(original, path="../escape")))
        self.assertEqual(self.command("resolve", self.out).returncode, 1)
        self.assertFalse(self.out.exists())
        self.req.write_bytes(canonical(original))
        # Two exact pinned objects mutually depend on each other.
        def pinned(name, dep):
            raw = source_object(name, "1.0.0", {dep: "1.0.0"},
                                f"name={name}\nversion=1.0.0\nentry=main.dur\n".encode(),
                                {"main.dur": b"int value(){return 1;}\n"})
            pin = pin_bytes(raw)
            (self.workspace / ".dur-cache" / (pin[7:] + ".json")).write_bytes(raw)
            return pin
        cyclic = canonical({"format": "dur-offline-index/1", "packages": {
            "library": {"1.0.0": pinned("library", "support")},
            "support": {"1.0.0": pinned("support", "library")},
        }})
        self.index.write_bytes(cyclic)
        result = self.command("resolve", self.out, pin_bytes(cyclic))
        self.assertEqual(result.returncode, 1)
        self.assertIn(b"acyclic", result.stderr)
        self.assertFalse(self.out.exists())
        missing = canonical({"format": "dur-offline-index/1", "packages": {
            "library": {"1.0.0": "sha256:" + "0" * 64},
            "support": {"1.0.0": "sha256:" + "0" * 64},
        }})
        self.index.write_bytes(missing)
        self.assertEqual(self.command("resolve", self.out, pin_bytes(missing)).returncode, 1)
        self.assertFalse(self.out.exists())


if __name__ == "__main__":
    unittest.main()
