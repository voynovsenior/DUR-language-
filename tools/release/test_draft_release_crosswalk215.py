"""The non-normative source crosswalk must not hide a changed requirement."""
from copy import deepcopy
import json
import unittest
from unittest.mock import patch

import draft_release_crosswalk215 as crosswalk


class DraftReleaseCrosswalkTests(unittest.TestCase):
    def setUp(self):
        root = crosswalk.spec.ROOT
        self.sources = {name: (root / name).read_bytes() for name in crosswalk.SOURCES}
        self.mapping = json.loads((root / crosswalk.CROSSWALK).read_bytes())
        self.gates = json.loads((root / crosswalk.GATES).read_bytes())["gates"]
        ids = sorted({profile for rows in self.mapping["sources"].values() for row in rows
                      for profile in row["draft_profiles"]})
        self.index = {"tree": "a" * 40, "distinct_draft_rules": 1, "draft_cases": 1,
                      "profiles": [{"profile": profile, "cases": 1} for profile in ids]}

    def audit(self, mapping=None, sources=None):
        data = dict(self.sources if sources is None else sources)
        data[crosswalk.CROSSWALK] = json.dumps(self.mapping if mapping is None else mapping).encode()
        with (patch.object(crosswalk.p, "blob", side_effect=lambda *v: data[v[-1]]),
              patch.object(crosswalk.p, "tracked_gates", return_value=self.gates),
              patch.object(crosswalk.inventory, "inventory", return_value=self.index)):
            return crosswalk.audit(None, "b" * 40)

    def test_is_not_a_release_and_maps_all_original_gates(self):
        result = self.audit()
        self.assertEqual(result["mapped_gates"], 17)
        self.assertFalse(result["executed"])
        self.assertFalse(result["publish_allowed"])
        self.assertFalse(result["normative"])

    def test_cannot_silently_ignore_an_added_roadmap_item(self):
        sources = {**self.sources, "ROADMAP.md": self.sources["ROADMAP.md"] + b"\n- [ ] New requirement\n"}
        with self.assertRaisesRegex(ValueError, "roadmap items changed"):
            self.audit(sources=sources)

    def test_cannot_link_untracked_development_fixtures(self):
        wrong = deepcopy(self.mapping)
        wrong["sources"]["ROADMAP.md"][0]["draft_profiles"].append("fictional-draft")
        with self.assertRaisesRegex(ValueError, "unknown draft fixtures"):
            self.audit(mapping=wrong)


if __name__ == "__main__":
    unittest.main()
