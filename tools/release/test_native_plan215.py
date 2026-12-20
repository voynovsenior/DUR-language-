import json
import unittest

import native_plan215 as plan


class NativePlanFixtures(unittest.TestCase):
    def cases(self):
        return json.loads((plan.spec.ROOT / plan.FIXTURE_PATH).read_bytes())

    def test_families_require_their_exact_tracked_rule(self):
        base = self.cases()
        known = set(plan.FAMILIES.values())
        self.assertEqual(len(plan.fixtures(json.dumps(base).encode(), known)), 2)
        for wrong in ("DUR-RECORD-BUDGET", "DUR-NOT-TRACKED"):
            candidate = self.cases()
            candidate["cases"][0]["draft_rule"] = wrong
            with self.assertRaisesRegex(ValueError, "must link its tracked draft rule"):
                plan.fixtures(json.dumps(candidate).encode(), known)

    def test_ids_are_unique_local_names(self):
        for identity in ("../escape", ".", "nested/invalid", "array-projection-limit"):
            candidate = self.cases()
            candidate["cases"][1]["id"] = identity
            with self.assertRaisesRegex(ValueError, "invalid or repeated"):
                plan.fixtures(json.dumps(candidate).encode(), set(plan.FAMILIES.values()))

    def test_expected_renderer_preserves_language_admission(self):
        expected = plan.expected_plan()
        self.assertTrue(expected["report"]["ok"])
        self.assertEqual(expected["functions"][1], {
            "name": "over", "lowering": "checked-ast", "reason": "aggregate-projection-limit",
        })


if __name__ == "__main__":
    unittest.main()
