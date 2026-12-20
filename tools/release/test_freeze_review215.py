"""Non-normative fixture assembly must not silently lose provenance or narrow obligations."""
import copy
import hashlib
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import json
import unittest
from unittest.mock import patch

import freeze_review215 as f


class FreezeReviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = f.spec.ROOT
        cls.head = f.p.git(cls.root, "rev-parse", "HEAD").decode().strip()
        cls.r = f.review(cls.root, cls.head)

    def test_is_not_a_release_and_does_not_drop_unmapped_obligations(self):
        r = self.r
        self.assertTrue(all(r[key] is False for key in ("normative", "complete", "executed", "publish_allowed")))
        self.assertEqual(len(r["original_topic_gaps"]), len(f.crosswalk.SOURCES))
        self.assertTrue(all(row["remaining"] for rows in r["original_topic_gaps"].values() for row in rows))
        special = {s["profile"] for s in r["specialized_observations"]}
        self.assertEqual(special, set())
        self.assertTrue(any(x["profile_rejection"] is None for x in r["unassigned_profile_observations"]))
        self.assertNotIn("DUR-RECORD-BUDGET", r["missing_outcomes_in_reusable_cases"])

    def test_each_emitted_row_has_a_unique_source_and_the_declared_rule(self):
        r = self.r
        src = {}
        for case in r["fixture_declarations"]:
            path, index = r["fixture_origin"][case["id"]]
            if path not in src:
                src[path] = {row["id"]: row for row in f.p.parse(f.p.blob(self.root, self.head, path))["cases"]}
            original = src[path][index]
            self.assertEqual(case["files"], original["files"])
            self.assertEqual(case["rule"], original.get("rule", original.get("draft_rule", original.get("admission_rule"))))
        self.assertEqual(len(r["fixture_origin"]), len(r["fixture_declarations"]))
        self.assertEqual(r["represented_rules"], sum(bool(v) for v in r["draft_rule_operations"].values()))

    def test_interface_review_roundtrips_exact_inputs_and_every_cli_observable(self):
        adapter = self.r["module_interface_review"]
        rows = f.interface_review.check_binding(self.root, self.head, adapter)
        raw = f.p.blob(self.root, self.head, adapter["fixtures_path"])
        self.assertEqual(adapter["fixtures_sha256"], f.p.digest(raw))
        self.assertEqual(rows, f.p.parse(raw)["cases"])
        self.assertEqual({r["args"][0] for r in rows}, f.interface_review.interfaces.COMMANDS)
        self.assertEqual({(r["rule"], r["expected"]["exit"]) for r in rows},
                         {(rule, status) for rule in adapter["rules"] for status in (0, 1)})
        self.assertTrue(all(not self.r["draft_rule_operations"][r] for r in adapter["rules"]))
        self.assertFalse(adapter["executed"] or adapter["publish_allowed"])

    def test_draft_interface_index_requires_exact_order_bytes_and_integer_status(self):
        b = self.r["module_interface_review"]
        results = [{"id": c["id"], "rule": c["rule"], "command": c["args"][0], "passed": True,
                    "observation": {"exit": c["expected"]["exit"],
                                    **{k + "_sha256": f.p.digest(c["expected"][k].encode())
                                       for k in ("stdout", "stderr")}}} for c in b["cases"]]
        def index(rows):
            return f.interface_review.review_index(b, {"compiler": "test", "results": rows}, "a" * 64)
        d = index(results)
        self.assertFalse(d["normative"] or d["executable_commit_verified"] or d["publish_allowed"])
        self.assertEqual(d["fixtures_sha256"], b["fixtures_sha256"])
        grouped = [x["case"] for sides in d["rules"].values() for rows in sides.values() for x in rows]
        self.assertCountEqual(grouped, [c["id"] for c in b["cases"]])
        for mutation in ("missing", "reordered", "stdout_sha256", "stderr_sha256", "exit", "passed"):
            broken = copy.deepcopy(results)
            if mutation == "missing":
                broken.pop()
            elif mutation == "reordered":
                broken.reverse()
            elif mutation == "passed":
                broken[0]["passed"] = False
            else:
                broken[0]["observation"][mutation] = False if mutation == "exit" else "0" * 64
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                index(broken)

    def test_replay_rejects_lost_operands_mutated_expected_bytes_and_exit_type(self):
        original = self.r["module_interface_review"]
        for mutation in ("args", "stdout", "exit", "files", "commit"):
            altered = copy.deepcopy(original)
            row = altered["cases"][0]
            if mutation == "args":
                row["args"].pop()
            elif mutation == "stdout":
                row["expected"]["stdout"] += " "
            elif mutation == "exit":
                row["expected"]["exit"] = bool(row["expected"]["exit"])
            elif mutation == "files":
                row["files"].clear()
            else:
                altered["commit"] = "0" * 40
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                f.interface_review.check_binding(self.root, self.head, altered)

    def test_transaction_export_keeps_canonical_runtime_receipt_order_after_sorted_json(self):
        adapter = self.r["transaction_review"]
        wire = json.loads(json.dumps(adapter, sort_keys=True))
        rows = f.transaction_review.check_binding(self.root, self.head, wire)
        original = f.p.parse(f.p.blob(self.root, self.head, adapter["fixtures_path"]))["cases"]
        self.assertEqual(json.dumps(rows), json.dumps(original))
        self.assertEqual(set(adapter["rules"]), {r["rule"] for r in rows})
        self.assertEqual(self.r["transaction_steps"], sum(len(r["steps"]) for r in rows))
        self.assertTrue(all(not self.r["draft_rule_operations"][r] for r in adapter["rules"]))
        self.assertTrue(all(adapter[k] is False for k in ("executed", "normative", "publish_allowed")))

    def test_transaction_binding_rejects_lost_inputs_wires_errors_and_state_chain(self):
        adapter = self.r["transaction_review"]
        for field in ("wire", "source_error", "legacy", "args", "fuel", "after", "receipt", "state"):
            altered = copy.deepcopy(adapter)
            if field in ("wire", "source_error", "legacy"):
                row = next(r for r in altered["cases"] if r[field])
                row[field] = None
            else:
                step = next(s for r in altered["cases"] for s in r["steps"]
                            if (s[field] == "previous" if field == "state" else s[field] is not None))
                step[field] = True
            with self.subTest(field=field), self.assertRaises(ValueError):
                f.transaction_review.check_binding(self.root, self.head, altered)

    def test_executable_snapshot_is_bounded_and_independent_of_original(self):
        helper = f.interface_review.executable_input
        with tempfile.TemporaryDirectory() as work:
            binary = Path(work) / "dur"
            binary.write_bytes(b"first bytes")
            with helper.snapshot(binary) as (snapshot, digest):
                binary.write_bytes(b"changed bytes")
                self.assertEqual(snapshot.read_bytes(), b"first bytes")
                self.assertEqual(digest, hashlib.sha256(b"first bytes").hexdigest())
            self.assertFalse(snapshot.exists())
            with patch.object(helper.p, "MAX_ZIP", 8), self.assertRaises(ValueError):
                with helper.snapshot(binary):
                    self.fail("attempted to execute an oversized snapshot")

    @unittest.skipUnless(os.environ.get("DUR_REVIEW_OLDER_BIN_DIR"), "set to an older real dev binary pair")
    def test_real_replays_keep_fixture_commit_separate_from_older_binaries(self):
        older = Path(os.environ["DUR_REVIEW_OLDER_BIN_DIR"]).resolve(strict=True)
        suffix = ".exe" if os.name == "nt" else ""
        with tempfile.TemporaryDirectory() as work:
            report = Path(work) / "review.json"
            report.write_text(json.dumps(self.r, sort_keys=True), encoding="utf-8")
            for adapter, flag, name, cases in (
                (f.interface_review, "--compiler", "dur-next", self.r["module_interface_cases"]),
                (f.transaction_review, "--dur", "dur", self.r["transaction_cases"]),
            ):
                with self.subTest(adapter=adapter.__name__):
                    binary = older / (name + suffix)
                    p = subprocess.run(
                        [sys.executable, "-B", adapter.__file__, "--repo", self.root,
                         "--commit", self.head, "--review", report, flag, binary],
                        capture_output=True, timeout=120,
                    )
                    self.assertEqual((p.returncode, p.stderr), (0, b""))
                    result = json.loads(p.stdout)
                    self.assertEqual(result["commit"], self.head)
                    self.assertEqual(result["fixture_commit"], self.head)
                    self.assertEqual(result["executable_sha256"], hashlib.sha256(binary.read_bytes()).hexdigest())
                    self.assertIs(result["executable_commit_verified"], False)
                    self.assertIs(result["executed"], True)
                    self.assertIs(result["publish_allowed"], False)
                    self.assertEqual(result["cases"], cases)

    def test_explicit_profile_admission_remains_positive_on_both_sides(self):
        rows = [r for r in self.r["fixture_declarations"] if
                self.r["fixture_origin"][r["id"]][1] == "boolean-pattern-admitted"]
        self.assertEqual({r["operation"] for r in rows}, {"check-accept", "profile-accept"})
        self.assertTrue(all(r["rule"] == "DUR-BOOLMATCH-BRANCH" and r["expected"] is None for r in rows))
        self.assertFalse(self.r["unrepresented_operations"])

    def test_ownership_conflict_expectations_preserve_both_byte_spans(self):
        path = "docs/specification/DUR-2.1.5-named-ownership-cases.json"
        original = f.p.parse(f.p.blob(self.root, self.head, path))
        cases = {row["id"]: row for row in self.r["fixture_declarations"]}
        for ident, pair in original["conflict_ranges"].items():
            self.assertEqual({key: cases[ident]["expected"][key] for key in ("primary", "related")}, pair)
        self.assertTrue(original["conflict_ranges"])


if __name__ == "__main__":
    unittest.main()
