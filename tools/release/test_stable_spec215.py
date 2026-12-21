"""Synthetic candidate provenance plus optional public-CLI fixtures, never a release."""
from copy import deepcopy
from io import BytesIO
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

import preflight214 as p
import stable_spec215 as s
import stable_spec_receipt215 as receipt


NORMATIVE = {"schema": 1, "version": s.VERSION, "rules": {
    "DUR-TEST-SCALAR": ["check-accept", "check-reject", "native-run"],
    "DUR-TEST-HOST": ["check-reject", "host-runtime"],
    "DUR-TEST-PROFILE": ["profile-accept", "profile-reject"],
}}
CASES = {"schema": 1, "version": s.VERSION, "cases": [
    {"id": "test-check-accept", "rule": "DUR-TEST-SCALAR", "operation": "check-accept", "entry": "source",
     "files": {"main.dur": "int main() { return 42; }"}, "expected": None},
    {"id": "test-check-reject", "rule": "DUR-TEST-SCALAR", "operation": "check-reject", "entry": "source",
     "files": {"main.dur": "int main() { int x = absent; return x; }"},
     "expected": {"stage": "type", "message": "main: unknown variable: absent"}},
    {"id": "test-native-trap", "rule": "DUR-TEST-SCALAR", "operation": "native-run", "entry": "source",
     "files": {"main.dur": "int main() { return 1 / 0; }"},
     "expected": {"exit": 1, "stdout": "", "stderr": "DUR: arithmetic trap: division by zero\n"}},
    {"id": "test-host-rejected-in-pure-code", "rule": "DUR-TEST-HOST", "operation": "check-reject",
     "entry": "source",
     "files": {"main.dur": 'pure int output(){return print_text("fixture");}int main(){return 42;}'},
     "expected": {"stage": "type", "message":
                  "pure function output has external effect: output -> console output (print_text)"}},
    {"id": "test-profile-admits-pure-int", "rule": "DUR-TEST-PROFILE", "operation": "profile-accept",
     "entry": "source", "files": {"main.dur": "int main(){return 42;}"}, "expected": None},
    {"id": "test-profile-rejects-floats", "rule": "DUR-TEST-PROFILE", "operation": "profile-reject",
     "entry": "package", "files": {"main.dur": "int main(){float64 v=2.0;return 42;}",
                                    "dur.project": "name=test_profile\nversion=1.0.0\nentry=main.dur\n"},
     "expected": {"stage": "profile", "message":
                  "deterministic profile: main: binding type must use int or bool, found Float"}},
    {"id": "test-host-runtime", "rule": "DUR-TEST-HOST", "operation": "host-runtime", "entry": "source",
     "files": {"main.dur": 'int main() { int logged = print_text("fixture-host-observable"); return 42; }'},
     "expected": {"exit": 0, "stdout": "fixture-host-observable\n42\n", "stderr": ""}},
]}


class FakeActions:
    def __init__(self, identity, report):
        run, attempt, repo_id, artifact, commit = 37, 2, 95, 98, identity["commit"]
        stream = BytesIO()
        with ZipFile(stream, "w") as archive:
            archive.writestr(s.OBSERVATION, json.dumps(report))
        self.raw = stream.getvalue()
        base = f"runs/{run}/attempts/{attempt}"
        self.db = {
            base: {"id": run, "run_attempt": attempt, "head_sha": commit,
                   "head_commit": {"tree_id": identity["tree"]}, "repository": {"id": repo_id, "full_name": p.REPO},
                   "head_repository": {"id": repo_id}, "status": "completed", "conclusion": "success",
                   "event": "push", "path": s.WORKFLOW, "head_branch": "release/2.1.5"},
            f"{base}/jobs?per_page=100": {"total_count": 1, "jobs": [
                {"id": 19, "name": s.JOB, "head_sha": commit, "run_id": run,
                 "status": "completed", "conclusion": "success"}
            ]},
            f"runs/{run}/artifacts?per_page=100": {"total_count": 1, "artifacts": [
                {"id": artifact, "name": s.artifact_name(attempt), "expired": False,
                 "digest": "sha256:" + p.digest(self.raw), "size_in_bytes": len(self.raw),
                 "workflow_run": {"id": run, "head_sha": commit,
                                  "repository_id": repo_id, "head_repository_id": repo_id}}
            ]},
        }

    def json(self, route):
        return self.db[route]

    def archive(self, ident):
        assert ident == 98
        return self.raw


class StableSpecTests(unittest.TestCase):
    def repo(self, cases=True, normative=True, *, rules=None):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        p.git(root, "init", "-q")
        (root / "README.md").write_text("TEST FIXTURE ONLY\n", encoding="utf-8")
        for create, rel, obj in ((cases, s.FIXTURES, CASES),
                                 (normative, s.NORMATIVE, NORMATIVE if rules is None else rules)):
            if create:
                dest = root / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_text(json.dumps(obj), encoding="utf-8")
        p.git(root, "add", ".")
        p.git(root, "-c", "user.name=Test fixture", "-c", "user.email=fixture@example.invalid",
              "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null", "commit", "-qm", "test fixture")
        return (root, p.git(root, "rev-parse", "HEAD").decode().strip(),
                p.git(root, "rev-parse", "HEAD^{tree}").decode().strip())

    @staticmethod
    def observation(identity, info):
        return {"schema": 1, "kind": "stable-spec-observation", "candidate": identity, "attempt": 2,
                "compiler_version": s.CLI_VERSION, "host": s.RUST_HOST, "rust_release": s.r.PIN,
                "complete": True, "host_runtime": True, "normative_sha256": identity["normative_sha256"],
                "fixtures_sha256": info["fixtures_sha256"], "results": s.result_list(info),
                "actions_provenance_attested": False, "publish_allowed": False}

    def test_spec_case_paths_use_the_native_executable_suffix(self):
        folder = Path("local")
        for os_name, expected in (("nt", "candidate-debug.exe"), ("posix", "candidate-debug")):
            with patch.object(s.os, "name", os_name):
                self.assertEqual(s.candidate_binary(folder, "debug").name, expected)

    def test_exact_commit_fixture_receipt_roundtrip(self):
        repo, commit, tree = self.repo()
        identity, normative, info = s.tracked(repo, commit, tree)
        s.clean_checkout(repo, identity)
        api = FakeActions(identity, self.observation(identity, info))
        doc = receipt.finalize(api, identity, info, 37, 2)
        s.validate_receipt(doc, identity, normative, repo=repo)
        self.assertEqual(doc["actions"]["artifact_id"], 98)
        self.assertEqual(len(doc["results"]), 7)
        self.assertFalse(doc["publish_allowed"])
        (repo / s.FIXTURES).write_text("dirty replacement", encoding="utf-8")
        s.validate_receipt(doc, identity, normative, repo=repo)  # reads Git, not mutable checkout
        with self.assertRaisesRegex(ValueError, "tracked clean"):
            s.clean_checkout(repo, identity)

    def test_normative_and_fixtures_must_exist_in_commit(self):
        for cases, normative, reason in [(True, False, "frozen stable rule inventory"),
                                         (False, True, "tracked executable case inventory")]:
            repo, commit, tree = self.repo(cases, normative)
            with self.assertRaisesRegex(ValueError, reason):
                s.tracked(repo, commit, tree)
            with self.assertRaisesRegex(ValueError, "commit/tree mismatch"):
                s.tracked(repo, commit, "a" * 40)

    def test_inventory_rejects_empty_partial_extra_and_traversal(self):
        required = s.operations_for(NORMATIVE)
        def alter(edit):
            table = deepcopy(CASES)
            edit(table["cases"])
            return table
        for bad in [alter(lambda cases: cases.pop()), alter(lambda cases: cases.append(cases[0])),
                    alter(lambda cases: cases[0]["files"].update({"../probe.dur": "x"})),
                    alter(lambda cases: cases[0].update(rule="DUR-UNTRACKED")),
                    alter(lambda cases: cases[1]["expected"].update(message="could not start host rustc"))]:
            with self.assertRaises(ValueError):
                s.validate_fixture_cases(bad, required)
        with self.assertRaisesRegex(ValueError, "positive, negative, native and host"):
            s.operations_for({**NORMATIVE, "rules": {"DUR-NARROW": ["check-accept"]}})
        self.assertEqual(s.contents({"hex": "ff"}), b"\xff")

    def test_hosted_fixture_arguments_are_exact_and_bounded(self):
        required = s.operations_for(NORMATIVE)
        def with_args(index, argv):
            table = deepcopy(CASES)
            table["cases"][index]["argv"] = argv
            return table

        values = ["-n", "", "é🦀", "a b", 'a"b', "c\\d"]
        self.assertEqual(s.validate_fixture_cases(with_args(6, values), required)[6]["argv"], values)
        self.assertEqual(s.validate_fixture_cases(with_args(6, [""] * 65), required)[6]["argv"],
                         [""] * 65)
        for index, bad in ((0, []), (2, []), (6, None), (6, "x"), (6, [1]),
                           (6, ["x\0y"]), (6, ["\ud800"]), (6, [""] * 66),
                           (6, ["é" * 4097])):
            with self.subTest(index=index, input=repr(bad)[:40]), self.assertRaises(ValueError):
                s.validate_fixture_cases(with_args(index, bad), required)

        binary = Path("native-binary")
        result = s.subprocess.CompletedProcess([], 0, b"42\n", b"")
        with patch.object(Path, "is_file", return_value=True), patch.object(Path, "is_symlink", return_value=False), \
                patch.object(s, "run", return_value=result) as invocation:
            s.check_native_outcome(binary, Path("fixture"), {}, "debug",
                                   {"exit": 0, "stdout": "42\n", "stderr": ""}, values)
        invocation.assert_called_once_with([binary, *values], Path("fixture"), {}, timeout=15)

    def test_location_expectations_are_bound_to_actual_fixture_bytes(self):
        required = s.operations_for(NORMATIVE)
        def table_with(**locations):
            table = deepcopy(CASES)
            table["cases"][1]["files"]["main.dur"] = "é🦀"
            table["cases"][1]["expected"].update(locations)
            return table

        good = {"file": "main.dur", "start": 2, "end": 6}
        for extra in ({}, {"primary": None}, {"primary": good, "related": None}):
            s.validate_fixture_cases(table_with(**extra), required)
        for extra in ({"primary": {**good, "file": "missing.dur"}},
                      {"primary": {**good, "file": "../main.dur"}},
                      {"primary": {**good, "end": 7}},
                      {"primary": {**good, "start": True}},
                      {"primary": {**good, "end": 2}},
                      {"primary": {**good, "extra": 1}},
                      {"primary": True},
                      {"related": None}):
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                s.validate_fixture_cases(table_with(**extra), required)

    def test_matching_message_is_not_enough_when_primary_or_related_is_asserted(self):
        case = deepcopy(CASES["cases"][1])
        case["expected"] = {"stage": "ownership", "message": "DUR-O002: conflict"}
        primary = {"file": "main.dur", "start": 4, "end": 5}
        related = {"file": "main.dur", "start": 8, "end": 9}
        fields = {"severity": "error", "stage": "ownership", "code": "DUR-E-OWNERSHIP",
                  "message": case["expected"]["message"]}
        rows = [
            ({}, {}, None),
            ({"primary": None}, {}, None),
            ({"primary": None}, {"primary": primary, "related": related}, "primary"),
            ({"primary": primary, "related": related}, {"primary": primary, "related": related}, None),
            ({"primary": primary, "related": related}, {"primary": primary, "related": {**related, "end": 10}}, "related"),
            ({"primary": primary, "related": related}, {"primary": related, "related": primary}, "primary"),
            ({"primary": primary, "related": related}, {}, "primary"),
        ]
        for wanted, seen, mismatch in rows:
            with self.subTest(wanted=wanted, seen=seen), tempfile.TemporaryDirectory() as name:
                folder = Path(name)
                candidate = {**case, "expected": {**case["expected"], **wanted}}
                report = json.dumps({"ok": False, "diagnostic": {**fields, **seen}}).encode()
                result = s.subprocess.CompletedProcess([], 1, report, b"")
                with patch.object(s, "run", return_value=result):
                    if mismatch:
                        with self.assertRaisesRegex(ValueError, "wrong rejection " + mismatch + " location"):
                            s.run_case("compiler", candidate, folder / "case", {}, folder / "tools")
                    else:
                        s.run_case("compiler", candidate, folder / "case", {}, folder / "tools")

    def test_stable_requires_per_rule_outcomes_even_when_all_operations_are_present(self):
        normative = deepcopy(NORMATIVE)
        cases = deepcopy(CASES)
        del cases["cases"][3]
        normative["rules"]["DUR-TEST-HOST"].remove("check-reject")
        required = s.operations_for(normative)
        declared = s.validate_fixture_cases(cases, required)
        with self.assertRaisesRegex(ValueError, "missing a rejected or trapped witness.*DUR-TEST-HOST"):
            s.require_rule_outcomes(declared)

        cases = deepcopy(CASES)
        cases["cases"][-1]["expected"] = {
            "exit": 1, "stdout": "", "stderr": "DUR runtime error: invalid JSON\n"}
        declared = s.validate_fixture_cases(cases, s.operations_for(NORMATIVE))
        with self.assertRaisesRegex(ValueError, "missing an accepted witness.*DUR-TEST-HOST"):
            s.require_rule_outcomes(declared)
        s.require_rule_outcomes(CASES["cases"])

    def test_frozen_inventory_cannot_omit_the_deterministic_profile(self):
        normative = deepcopy(NORMATIVE)
        del normative["rules"]["DUR-TEST-PROFILE"]
        s.operations_for(normative)  # Ordinary draft policy stays unchanged.
        repo, commit, tree = self.repo(rules=normative)
        with self.assertRaisesRegex(ValueError, "requires explicit acceptance and rejection of the deterministic profile"):
            s.tracked(repo, commit, tree)

    def test_profile_requires_the_deterministic_command_and_a_profile_error(self):
        declared = deepcopy(CASES)
        reject = next(row for row in declared["cases"] if row["operation"] == "profile-reject")
        reject["expected"]["stage"] = "type"
        with self.assertRaisesRegex(ValueError, "exact deterministic profile rejection"):
            s.validate_fixture_cases(declared, s.operations_for(NORMATIVE))

        reject = next(row for row in CASES["cases"] if row["operation"] == "profile-reject")
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name)
            with patch.object(s, "run") as run:
                run.side_effect = [
                    s.subprocess.CompletedProcess([], 0, b'{"ok":true,"diagnostic":null}', b''),
                    s.subprocess.CompletedProcess([], 1, json.dumps({"ok": False, "diagnostic": {
                        "severity": "error", "stage": "profile", "code": "DUR-E-PROFILE",
                        "message": reject["expected"]["message"]}}).encode(), b''),
                ]
                s.run_case("compiler", reject, folder / "case", {}, folder / "tools")
                self.assertEqual([x.args[0][1:] for x in run.call_args_list],
                                 [["package", "check-json", "."],
                                  ["package", "check-deterministic-json", "."]])
                self.assertTrue(all(x.args[2]["PATH"] == str(folder / "tools")
                                    for x in run.call_args_list))

    def test_profile_precondition_requires_actual_json_boolean(self):
        for case in (c for c in CASES["cases"] if c["operation"] in s.PROFILE_OPERATIONS):
            for bad in (1, 1.0):
                with self.subTest(operation=case["operation"], token=repr(bad)), tempfile.TemporaryDirectory() as name:
                    folder = Path(name)
                    ordinary = s.subprocess.CompletedProcess([], 0, json.dumps(
                        {"ok": bad, "diagnostic": None}).encode(), b"")
                    with patch.object(s, "run", return_value=ordinary) as run:
                        with self.assertRaisesRegex(ValueError, "must pass the ordinary checker"):
                            s.run_case("compiler", case, folder / "case", {}, folder / "tools")
                        self.assertEqual(run.call_count, 1)

    def test_provenance_rejects_dirty_attempt_and_invalid_observations(self):
        repo, commit, tree = self.repo()
        identity, normative, info = s.tracked(repo, commit, tree)
        fresh = self.observation(identity, info)
        for mutation in [dict(attempt=1), dict(compiler_version="DUR Next 2.1.5-dev"),
                         dict(fixtures_sha256="b" * 64), dict(results=fresh["results"][:-1]),
                         dict(results=[dict(fresh["results"][0], passed=1)] + fresh["results"][1:])]:
            with self.assertRaises(ValueError):
                receipt.finalize(FakeActions(identity, {**fresh, **mutation}), identity, info, 37, 2)
        for route, key, bad in [
            ("runs/37/attempts/2", "head_sha", "b" * 40),
            ("runs/37/attempts/2", "path", ".github/workflows/forged.yml"),
            ("runs/37/attempts/2", "head_branch", "dev/testing"),
            ("runs/37/attempts/2", "conclusion", "failure"),
        ]:
            api = FakeActions(identity, fresh)
            api.db[route][key] = bad
            with self.assertRaises(ValueError):
                receipt.finalize(api, identity, info, 37, 2)
        api = FakeActions(identity, fresh)
        api.raw += b"x"
        with self.assertRaisesRegex(ValueError, "digest or size"):
            receipt.finalize(api, identity, info, 37, 2)
        doc = receipt.finalize(FakeActions(identity, fresh), identity, info, 37, 2)
        with self.assertRaises(ValueError):
            s.validate_receipt({**doc, "fixtures_sha256": "b" * 64}, identity, normative, repo=repo)

    def test_fixture_cannot_pass_on_failed_subprocess(self):
        with tempfile.TemporaryDirectory() as name:
            path = Path(name)
            with patch.object(s, "run_case", side_effect=ValueError("test failure")):
                with self.assertRaisesRegex(ValueError, "test-check-accept: test failure"):
                    s.execute(Path("/not-used"), {"cases": CASES["cases"]}, path, {})

    def test_batch_keeps_canonical_results_and_package_cli(self):
        host = CASES["cases"][-1]
        cases = [{"id": "plain-first", **{k: v for k, v in CASES["cases"][0].items() if k != "id"}}]
        for index in range(s.HOST_OBSERVATION_BATCH + 1):
            cases.append({**host, "id": f"host-{index}"})
            if index == 2:
                cases.append({**host, "id": "package-host", "entry": "package"})
        info = {"cases": cases}
        with tempfile.TemporaryDirectory() as name:
            with patch.object(s, "observe_source_host_batch") as batch, patch.object(s, "run_case") as solo:
                actual = s.execute(Path("/not-used"), info, Path(name), {}, batch_host=True)
        self.assertEqual(actual, s.result_list(info))
        self.assertEqual([len(x.args[1]) for x in batch.call_args_list], [s.HOST_OBSERVATION_BATCH, 1])
        self.assertEqual([x.args[1]["id"] for x in solo.call_args_list], ["plain-first", "package-host"])

    def test_batch_fails_on_build_errors_and_missing_executables(self):
        host = CASES["cases"][-1]
        cases = [{**host, "id": "left"}, {**host, "id": "right"}]
        for status, stderr, reason in [
            (1, b"build-batch item 2: failed", "right: hosted debug batch could not build"),
            (0, b"", "left: debug: candidate case could not build"),
        ]:
            with self.subTest(status=status), tempfile.TemporaryDirectory() as name:
                with patch.object(s, "check_runtime_lowering"), patch.object(
                    s, "run", return_value=s.subprocess.CompletedProcess([], status, b"", stderr)
                ):
                    with self.assertRaisesRegex(ValueError, reason):
                        s.execute(Path("/not-used"), {"cases": cases}, Path(name), {}, batch_host=True)

    @unittest.skipUnless(os.environ.get("DUR_SPEC_FIXTURE_CLI"), "set to verify real hosted batches")
    def test_real_host_batch_preserves_independent_outcomes(self):
        tool = Path(os.environ["DUR_SPEC_FIXTURE_CLI"]).resolve(strict=True)
        env = {**os.environ, "CARGO_NET_OFFLINE": "true"}
        env.pop("DUR_NET_ADDR", None)
        env.pop("DUR_STORAGE_ROOT", None)
        host = CASES["cases"][-1]
        alt = {**host, "id": "second-host-runtime",
               "files": {"main.dur": 'int main(){ int logged = print_text("second"); return 71; }'},
               "expected": {"exit": 0, "stdout": "second\n71\n", "stderr": ""}}
        info = {"cases": [host, CASES["cases"][0], alt]}
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            separate, batched = root / "separate", root / "batched"
            separate.mkdir()
            batched.mkdir()
            self.assertEqual(s.execute(tool, info, separate, env),
                             s.execute(tool, info, batched, env, batch_host=True))
            self.assertTrue(s.candidate_binary(batched / "cases" / alt["id"], "debug").is_file())

    @unittest.skipUnless(os.environ.get("DUR_SPEC_FIXTURE_CLI"), "set to run seven fixtures with a real development CLI")
    def test_real_cli_cases_do_not_imply_stability(self):
        tool = Path(os.environ["DUR_SPEC_FIXTURE_CLI"]).resolve(strict=True)
        with tempfile.TemporaryDirectory() as name:
            env = {**os.environ, "CARGO_NET_OFFLINE": "true"}
            env.pop("DUR_NET_ADDR", None)
            env.pop("DUR_STORAGE_ROOT", None)
            out = s.execute(tool, {"cases": CASES["cases"]}, Path(name), env)
        self.assertEqual(len(out), 7)


if __name__ == "__main__":
    unittest.main()
