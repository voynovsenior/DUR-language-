"""Check that the profile fixture remains bounded and is not release evidence."""
from copy import deepcopy
import json
import unittest

import profile_partition215 as profile


class ProfileFixtures(unittest.TestCase):
    def test_paired_ordinary_and_deterministic_entries_are_committed(self):
        items = profile.fixtures(profile.FIXTURE.read_bytes())
        self.assertIn("package", {item["entry"] for item in items})
        self.assertTrue(any(item["profile_rejection"] is None for item in items))
        failures = [item for item in items if item["profile_rejection"] is not None]
        self.assertEqual(len(failures), 13)
        self.assertIn("ordinary-array", {item["id"] for item in failures})
        self.assertIn("unreachable-console-effect", {item["id"] for item in failures})

    def test_incomplete_pairs_and_bad_paths_fail_closed(self):
        content = json.loads(profile.FIXTURE.read_bytes())
        for edit in (
            lambda doc: doc.update(complete=True),
            lambda doc: doc["cases"].append(doc["cases"][0]),
            lambda doc: doc["cases"][0]["files"].update({"../outside.dur": ""}),
            lambda doc: doc.update(cases=[row for row in doc["cases"] if row["profile_rejection"]]),
        ):
            wrong = deepcopy(content)
            edit(wrong)
            with self.assertRaises(ValueError):
                profile.fixtures(json.dumps(wrong).encode())


if __name__ == "__main__":
    unittest.main()
