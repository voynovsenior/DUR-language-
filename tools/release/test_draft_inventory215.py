import subprocess
import unittest

import draft_inventory215 as audit
import stable_spec215 as spec


class DraftInventory(unittest.TestCase):
    def test_exact_git_draft_profiles_never_execute_or_accept_stable(self):
        commit = subprocess.check_output(
            ["git", "-C", str(spec.ROOT), "rev-parse", "HEAD"], text=True
        ).strip()
        result = audit.inventory(spec.ROOT, commit)
        rows = result["profiles"]
        self.assertEqual(result["commit"], commit)
        self.assertFalse(result["executed"])
        self.assertFalse(result["complete"])
        self.assertFalse(result["publish_allowed"])
        self.assertGreater(result["distinct_draft_rules"], 50)
        self.assertEqual(result["draft_cases"], sum(row["cases"] for row in rows))
        self.assertEqual({row["profile"] for row in rows},
                         {key + "-draft" for key in set(audit.native.TRANCHES) | audit.SPECIAL})
        for row in rows:
            self.assertEqual(row["cases"], sum(row["case_operations"].values()))

    def test_witness_index_connects_every_rule_to_exact_cases_without_changing_the_claim(self):
        commit = subprocess.check_output(
            ["git", "-C", str(spec.ROOT), "rev-parse", "HEAD"], text=True
        ).strip()
        compact = audit.inventory(spec.ROOT, commit)
        full = audit.inventory(spec.ROOT, commit, include_witnesses=True)
        self.assertFalse(full["executed"])
        self.assertFalse(full["complete"])
        self.assertFalse(full["publish_allowed"])
        indexed = []
        for summary, profile in zip(compact["profiles"], full["profiles"], strict=True):
            self.assertNotIn("witnesses_by_rule", summary)
            self.assertEqual(list(profile["witnesses_by_rule"]), profile["rule_ids"])
            self.assertTrue(profile["rules_path"].endswith(".md"))
            self.assertTrue(profile["fixtures_path"].endswith("-cases.json"))
            cases = [w for witnesses in profile["witnesses_by_rule"].values() for w in witnesses]
            self.assertEqual(len(cases), profile["cases"])
            self.assertEqual(len({case["id"] for case in cases}), len(cases))
            indexed.extend(cases)
        self.assertEqual(len(indexed), full["draft_cases"])
        self.assertTrue(any(c.get("checks_primary_and_related_range") for c in indexed))
        self.assertTrue(any(c.get("command") for c in indexed))
        self.assertTrue(any(c.get("portable_requests", 0) > 1 for c in indexed))
        tx = [c for c in indexed if "portable_request_outcomes" in c]
        self.assertTrue(tx)
        self.assertEqual({step["outcome"] for case in tx for step in case["portable_request_outcomes"]},
                         {"committed", "rolled_back", "request-rejected"})
        for case in tx:
            self.assertEqual([x["index"] for x in case["portable_request_outcomes"]],
                             list(range(case["portable_requests"])))

    def test_assertion_coverage_keeps_runtime_traps_distinct_from_acceptance(self):
        self.assertEqual(audit.primary_outcome({"expected": {"exit": 1}}, "native-run"), "trapped")
        self.assertEqual(audit.primary_outcome({"expected": {"exit": 0}}, "host-runtime"), "executed")
        self.assertEqual(audit.primary_outcome({}, "check-reject"), "rejected")
        self.assertEqual(audit.primary_outcome({}, "source-accept"), "accepted")
        commit = subprocess.check_output(
            ["git", "-C", str(spec.ROOT), "rev-parse", "HEAD"], text=True
        ).strip()
        result = audit.inventory(spec.ROOT, commit, include_coverage=True)
        self.assertFalse(result["executed"])
        self.assertFalse(result["publish_allowed"])
        evidence = result["assertion_coverage"]
        self.assertIn("DUR-ARRAY-INDEX", evidence["rules_by_outcome"]["executed"])
        self.assertIn("DUR-ARRAY-INDEX", evidence["rules_by_outcome"]["trapped"])
        self.assertNotIn("DUR-ARRAY-INDEX", evidence["no_positive_witness"])
        self.assertNotIn("DUR-ISUM-COPY", evidence["no_negative_witness"])
        self.assertNotIn("DUR-PARRAY-COPY", evidence["no_negative_witness"])
        self.assertIn("DUR-ARRAY-PROJECTION", evidence["no_negative_witness"])
        self.assertEqual(evidence["rules_with_renderer_boundary_witnesses"],
                         ["DUR-ARRAY-PROJECTION", "DUR-RECORD-BUDGET"])
        for rule in ("DUR-ARRAY-ADMISSION", "DUR-RECORD-ADMISSION", "DUR-ISUM-ADMISSION"):
            self.assertIn(rule, evidence["no_negative_witness"])
            self.assertIn(rule, evidence["rules_with_paired_profile_rejection"])
            self.assertNotIn(rule, evidence["no_primary_negative_or_paired_profile_rejection"])
        self.assertIn("DUR-ARRAY-PROJECTION", evidence["no_primary_negative_or_paired_profile_rejection"])
        self.assertIn("DUR-TRANSACTION-ROLLBACK", evidence["no_negative_witness"])
        self.assertIn("DUR-TRANSACTION-ROLLBACK", evidence["rules_with_negative_transaction_observation"])
        self.assertNotIn("DUR-TRANSACTION-ROLLBACK", evidence["no_indexed_negative_assertion"])
        self.assertIn("DUR-ARRAY-PROJECTION", evidence["no_indexed_negative_assertion"])
        self.assertNotIn("paired_profile_witnesses", result)

        for row in result["profiles"]:
            self.assertNotIn("witnesses_by_rule", row)

    def test_paired_profile_witnesses_only_link_existing_draft_rules(self):
        commit = subprocess.check_output(
            ["git", "-C", str(spec.ROOT), "rev-parse", "HEAD"], text=True
        ).strip()
        result = audit.inventory(spec.ROOT, commit, include_witnesses=True)
        paired = result["paired_profile_witnesses"]
        self.assertEqual(paired["fixtures_path"], audit.partition.FIXTURE_PATH)
        array = paired["witnesses_by_rule"]["DUR-ARRAY-ADMISSION"]
        self.assertEqual([row["id"] for row in array], ["ordinary-array", "unused-array-parameter"])
        self.assertTrue(all(row["ordinary"] == "accepted" and row["deterministic"] == "rejected"
                            for row in array))
        with self.assertRaisesRegex(ValueError, "unknown draft rule"):
            audit.paired_profile_links([{"id": "missing", "draft_rule": "DUR-FAKE-RULE",
                                         "profile_rejection": "deterministic profile: reason"}], set())

    def test_renderer_witnesses_do_not_impersonate_rejection(self):
        commit = subprocess.check_output(
            ["git", "-C", str(spec.ROOT), "rev-parse", "HEAD"], text=True
        ).strip()
        result = audit.inventory(spec.ROOT, commit, include_witnesses=True, include_coverage=True)
        for rule, witness in result["renderer_plan_witnesses"]["witnesses_by_rule"].items():
            self.assertEqual(witness["entries"], ["source", "package"])
            self.assertEqual(witness["edge"], "verified-ir")
            self.assertEqual(witness["over"], "checked-ast")
            self.assertEqual(witness["over_reason"], "aggregate-projection-limit")
            self.assertIn(rule, result["assertion_coverage"]["no_indexed_negative_assertion"])
        self.assertFalse(result["executed"])
        self.assertFalse(result["publish_allowed"])

    def test_refnames_and_abbreviations_are_not_frozen_commit_inputs(self):
        for value in ("HEAD", "1234567", "f" * 41):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "immutable"):
                audit.inventory(spec.ROOT, value)


if __name__ == "__main__":
    unittest.main()
