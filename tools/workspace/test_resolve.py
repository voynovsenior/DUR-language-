"""Focused tests for offline resolution and exact format-3 lock interoperability."""
from itertools import permutations, product
import json
import os
from pathlib import Path
from random import Random
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from dur_resolve import Solver, requirement, resolve
from dur_workspace import canonical, pin_bytes, snapshot, source_object, stage_sources


class ResolveTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / ".dur-cache").mkdir()
        (self.root / "app").mkdir()
        (self.root / "app" / "dur.project").write_text(
            "name=app\nversion=1.0.0\nentry=main.dur\n", encoding="utf-8")
        (self.root / "app" / "main.dur").write_text(
            "module app scoped;import vendor.library.main;int main(){return vendor.library.main.value();}",
            encoding="utf-8")
        self.req, self.reg = self.root / "needs.json", self.root / "registry.json"

    def package(self, name, version, deps):
        raw = source_object(name, version, deps,
                            f"name={name}\nversion={version}\nentry=main.dur\n".encode(),
                            {"main.dur": f"module vendor.{name}.main;pub int value(){{return 42;}}".encode()})
        pin = pin_bytes(raw)
        (self.root / ".dur-cache" / (pin.split(":")[1] + ".json")).write_bytes(raw)
        return pin

    def request(self, deps):
        self.req.write_bytes(canonical({
            "format": "dur-requirements/1", "root": "app", "version": "1.0.0", "path": "app",
            "sources": ["main.dur"], "dependencies": deps,
        }))

    def index(self, pkgs):
        raw = canonical({"format": "dur-offline-index/1", "packages": pkgs})
        self.reg.write_bytes(raw)
        return pin_bytes(raw)

    def test_redirected_resolver_output_is_portable_workspace_input(self):
        pin = self.index({"library": {"1.0.0": self.package("library", "1.0.0", {})}})
        self.request({"library": "^1.0.0"})
        tools = Path(__file__).resolve().parent
        args = [sys.executable, tools / "dur_resolve.py", self.root,
                "--requirements", self.req, "--index", self.reg, "--index-pin", pin]
        config = self.root / "dur.workspace.json"
        expected = resolve(self.root, self.req, self.reg, pin)
        expected_bytes = (json.dumps(expected, indent=2, sort_keys=True) + "\n").encode("utf-8")
        for encoding in ("utf-8", "utf-16"):
            with self.subTest(encoding=encoding):
                with config.open("wb") as stream:
                    subprocess.run(args, stdout=stream, stderr=subprocess.PIPE, check=True,
                                   env=dict(os.environ, PYTHONIOENCODING=encoding), timeout=30)
                self.assertEqual(config.read_bytes(), expected_bytes)
                for command in ("lock", "verify"):
                    subprocess.run([sys.executable, tools / "dur_workspace.py", command, self.root],
                                   capture_output=True, check=True, timeout=30)

    def test_source_inventory_permutations_produce_identical_workspace_config_and_lock(self):
        pin = self.index({})
        self.request({})
        manifest = json.loads(self.req.read_bytes())
        sources = ["main.dur", "alpha.dur", "beta.dur"]
        for name in sources[1:]:
            (self.root / "app" / name).write_bytes(b"// additional source module\n")
        tools = Path(__file__).resolve().parent
        args = [sys.executable, tools / "dur_resolve.py", self.root,
                "--requirements", self.req, "--index", self.reg, "--index-pin", pin]
        expected = None
        for order in permutations(sources):
            self.req.write_bytes(canonical(dict(manifest, sources=list(order))))
            actual = subprocess.run(args, capture_output=True, timeout=30, check=True).stdout
            (self.root / "dur.workspace.json").write_bytes(actual)
            for verb in ("lock", "verify"):
                subprocess.run([sys.executable, tools / "dur_workspace.py", verb, self.root],
                               capture_output=True, timeout=30, check=True)
            pair = actual, (self.root / "dur.lock").read_bytes()
            if expected is None:
                expected = pair
            self.assertEqual(expected, pair, order)
            self.assertEqual(json.loads(actual)["packages"]["app"]["sources"], sorted(sources))
        for bad in (["main.dur", "main.dur"], ["main.dur", 1]):
            self.req.write_bytes(canonical(dict(manifest, sources=bad)))
            failure = subprocess.run(args, capture_output=True, timeout=30)
            self.assertEqual((failure.returncode, failure.stdout), (1, b""))
            self.assertIn(b"DUR offline resolver:", failure.stderr)
            self.assertNotIn(b"Traceback", failure.stderr)

    def test_strict_version_ranges(self):
        edge = requirement("^0.1.4")
        self.assertTrue(edge.includes((0, 1, 21)))
        self.assertFalse(edge.includes((0, 2, 0)))
        self.assertTrue(requirement("^0.0.4").includes((0, 0, 4)))
        self.assertFalse(requirement("^0.0.4").includes((0, 0, 5)))
        self.assertTrue(requirement(">=1.2.3 <1.4.0").includes((1, 3, 0)))
        self.assertFalse(requirement(">=1.2.3 <1.4.0").includes((1, 4, 0)))
        for text in ["1.*", "01.2.3", "1.2.3-alpha", ">=2.0.0 <1.0.0", "9999999999.0.0"]:
            with self.subTest(text=text):
                with self.assertRaises(ValueError):
                    requirement(text)

    def test_backtracks_and_builds_a_strict_existing_lock_without_side_effects(self):
        older = self.package("library", "1.2.0", {"support": "1.1.0"})
        newer = self.package("library", "1.3.0", {"support": "1.2.0"})
        supporter = self.package("support", "1.1.0", {})
        other = self.package("support", "1.2.0", {})
        unused = self.package("unused", "1.0.0", {})
        self.request({"library": "^1.0.0", "support": ">=1.0.0 <1.2.0"})
        pin = self.index({"library": {"1.3.0": newer, "1.2.0": older},
                          "support": {"1.1.0": supporter, "1.2.0": other},
                          "unused": {"1.0.0": unused}})
        one = resolve(self.root, self.req, self.reg, pin)
        two = resolve(self.root, self.req, self.reg, pin)
        self.assertEqual(one, two)
        self.assertEqual(one["packages"]["library"], {"version": "1.2.0", "pin": older})
        self.assertEqual(one["packages"]["support"], {"version": "1.1.0", "pin": supporter})
        self.assertNotIn("unused", one["packages"])
        self.assertFalse((self.root / "dur.lock").exists())
        self.assertFalse((self.root / "dur.workspace.json").exists())
        (self.root / "dur.workspace.json").write_bytes(canonical(one))
        lock, staged = snapshot(self.root)
        self.assertEqual(json.loads(lock)["packages"]["library"]["version"], "1.2.0")
        self.assertIn(b"app library support", staged["dur.imports.v1"])
        compiler = os.environ.get("DUR_TEST_COMPILER")
        if compiler:
            with tempfile.TemporaryDirectory() as work:
                dur = Path(work)
                stage_sources(dur, staged)
                checked = subprocess.run([compiler, "package", "check", dur],
                    capture_output=True, text=True, timeout=30)
                self.assertEqual((checked.returncode, checked.stdout, checked.stderr), (0, "OK\n", ""))
                native = subprocess.run([compiler, "package", "run-deterministic", "--profile", "speed", dur],
                    capture_output=True, text=True, timeout=120)
                self.assertEqual((native.returncode, native.stdout, native.stderr), (0, "42\n", ""))


    def test_falls_back_from_a_cycle_and_rejects_unsatisfied_requirements(self):
        old = self.package("library", "1.0.0", {})
        cyclic = self.package("library", "1.1.0", {"support": "2.0.0"})
        support = self.package("support", "2.0.0", {"library": "1.1.0"})
        pin = self.index({"library": {"1.0.0": old, "1.1.0": cyclic}, "support": {"2.0.0": support}})
        self.request({"library": "^1.0.0"})
        self.assertEqual(resolve(self.root, self.req, self.reg, pin)["packages"]["library"]["version"], "1.0.0")
        self.request({"library": "=1.1.0"})
        with self.assertRaisesRegex(ValueError, "no compatible acyclic solution"):
            resolve(self.root, self.req, self.reg, pin)
        self.request({"library": "^9.0.0"})
        with self.assertRaisesRegex(ValueError, "no compatible acyclic solution"):
            resolve(self.root, self.req, self.reg, pin)

    def test_impossible_late_dependency_does_not_exhaust_search_before_valid_branch(self):
        older = self.package("library", "1.0.0", {"zzsupport": "1.0.0"})
        newer = self.package("library", "1.1.0", {"zzsupport": "2.0.0"})
        support = self.package("zzsupport", "1.0.0", {})
        packages = {"library": {"1.0.0": older, "1.1.0": newer},
                    "zzsupport": {"1.0.0": support}}
        wants = {"library": "^1.0.0"}
        for n in range(10):
            name = f"mid{n}"
            packages[name] = {v: self.package(name, v, {}) for v in ("1.0.0", "1.1.0")}
            wants[name] = "^1.0.0"
        self.request(wants)
        pin = self.index(packages)
        # Without forward checking the doomed newest branch enumerates all
        # combinations of the middle packages before noticing zzsupport.
        with patch("dur_resolve.MAX_STATES", 32):
            result = resolve(self.root, self.req, self.reg, pin)
        self.assertEqual(result["packages"]["library"], {"version": "1.0.0", "pin": older})
        self.assertEqual(result["packages"]["zzsupport"]["version"], "1.0.0")
        for n in range(10):
            self.assertEqual(result["packages"][f"mid{n}"]["version"], "1.1.0")
        self.assertFalse((self.root / "dur.lock").exists())

    def test_closed_cycle_is_pruned_before_unrelated_version_combinations(self):
        older = self.package("library", "1.0.0", {})
        newest = self.package("library", "1.1.0", {"anchor": "2.0.0"})
        support = self.package("anchor", "2.0.0", {"library": "1.1.0"})
        packages = {"library": {"1.0.0": older, "1.1.0": newest},
                    "anchor": {"2.0.0": support}}
        wants = {"library": "^1.0.0"}
        for n in range(10):
            name = f"mid{n}"
            packages[name] = {v: self.package(name, v, {}) for v in ("1.0.0", "1.1.0")}
            wants[name] = "^1.0.0"
        self.request(wants)
        pin = self.index(packages)
        with patch("dur_resolve.MAX_STATES", 32):
            result = resolve(self.root, self.req, self.reg, pin)
            # Demonstrate what this unchanged budget buys with the same exact fixture.
            with patch("dur_resolve.closes_cycle", return_value=False):
                with self.assertRaisesRegex(ValueError, "offline resolver state budget exceeded"):
                    resolve(self.root, self.req, self.reg, pin)
        self.assertEqual(result["packages"]["library"], {"version": "1.0.0", "pin": older})
        self.assertNotIn("anchor", result["packages"])
        for n in range(10):
            self.assertEqual(result["packages"][f"mid{n}"]["version"], "1.1.0")
        self.assertFalse((self.root / "dur.lock").exists())

    def test_cycle_pruning_matches_independent_exhaustive_version_selection(self):
        names = ("alpha", "beta", "delta", "omega")
        labels = ("2.0.0", "1.0.0")
        index = {name: [((int(label[0]), 0, 0), label, "fixture") for label in labels]
                 for name in names}
        wanted = {name: [requirement(">=1.0.0 <3.0.0")] for name in names}
        random = Random(2150208)
        valid, invalid = 0, 0
        for trial in range(240):
            sources = {(name, label): {dep: random.choice(labels) for dep in names
                                       if random.randrange(6) < trial % 4}
                       for name in names for label in labels}
            expected = None
            for selection in product(labels, repeat=len(names)):
                versions = dict(zip(names, selection))
                edges = {name: set(sources[name, versions[name]]) for name in names}
                if any(versions[dep] != version
                       for name in names for dep, version in sources[name, versions[name]].items()):
                    continue
                while edges:
                    leaves = {name for name, deps in edges.items() if not deps}
                    if not leaves:
                        break
                    edges = {name: deps - leaves for name, deps in edges.items()
                             if name not in leaves}
                if not edges:
                    expected = versions
                    break
            solver = Solver(self.root, index, "app")
            with patch.object(solver, "dependencies", side_effect=lambda n, c: sources[n, c[1]]):
                selected = solver.solve({}, wanted, {})
            found = None if selected is None else {name: row[1] for name, row in selected.items()}
            self.assertEqual(found, expected, f"exact selected versions differ on graph {trial}")
            valid += found is not None
            invalid += found is None
        self.assertGreater(valid, 70)
        self.assertGreater(invalid, 70)

    def test_index_and_selected_package_integrity_are_required(self):
        pick = self.package("library", "1.0.0", {})
        pin = self.index({"library": {"1.0.0": pick}})
        self.request({"library": "1.0.0"})
        with self.assertRaisesRegex(ValueError, "offline index pin mismatch"):
            resolve(self.root, self.req, self.reg, "sha256:" + "1" * 64)
        where = self.root / ".dur-cache" / (pick.split(":")[1] + ".json")
        where.write_bytes(b"{}")
        with self.assertRaisesRegex(ValueError, "source pin mismatch"):
            resolve(self.root, self.req, self.reg, pin)


if __name__ == "__main__":
    unittest.main()
