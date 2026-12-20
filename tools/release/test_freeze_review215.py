"""Non-normative fixture assembly must not silently lose provenance or narrow obligations."""
import copy
import unittest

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
        self.assertEqual(special, {"dur3-source-args"})
        self.assertTrue(any(x["profile_rejection"] is None for x in r["unassigned_profile_observations"]))
        self.assertIn("DUR-RECORD-BUDGET", r["missing_outcomes_in_reusable_cases"])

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
