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

    def test_refnames_and_abbreviations_are_not_frozen_commit_inputs(self):
        for value in ("HEAD", "1234567", "f" * 41):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "immutable"):
                audit.inventory(spec.ROOT, value)


if __name__ == "__main__":
    unittest.main()
