"""The non-normative source crosswalk must not hide a changed requirement."""
from copy import deepcopy
import hashlib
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
        self.assertEqual(result["topics"], {
            "specifications/LANGUAGE.md": 11,
            "specifications/GRAMMAR.ebnf": 55,
            "specifications/COMPILER.md": 3,
            "specifications/SECURITY-MODEL.md": 2,
            "ROADMAP.md": 12,
        })
        self.assertFalse(result["executed"])
        self.assertFalse(result["publish_allowed"])
        self.assertFalse(result["normative"])

    def test_cannot_silently_ignore_an_added_roadmap_item(self):
        sources = {**self.sources, "ROADMAP.md": self.sources["ROADMAP.md"] + b"\n- [ ] New requirement\n"}
        with self.assertRaisesRegex(ValueError, "indexed topics changed"):
            self.audit(sources=sources)

    def test_cannot_miss_every_original_source(self):
        for name in crosswalk.SOURCES:
            with self.subTest(name=name):
                wrong = deepcopy(self.mapping)
                del wrong["sources"][name]
                del wrong["source_sha256"][name]
                with self.assertRaisesRegex(ValueError, "all original specifications"):
                    self.audit(mapping=wrong)

    def test_detects_new_grammar_production_even_if_digest_is_updated(self):
        name = "specifications/GRAMMAR.ebnf"
        sources = {**self.sources, name: self.sources[name] + b'\nnew-form = "new";\n'}
        wrong = deepcopy(self.mapping)
        wrong["source_sha256"][name] = hashlib.sha256(sources[name]).hexdigest()
        with self.assertRaisesRegex(ValueError, "indexed topics changed"):
            self.audit(mapping=wrong, sources=sources)

    def test_rejects_body_drift_without_a_topic_change(self):
        edits = {
            "specifications/GRAMMAR.ebnf": (b'"0b"', b'"0B"'),
            "specifications/LANGUAGE.md": (b"ASCII", b"Unicode"),
            "specifications/COMPILER.md": (b"initially", b"always"),
            "specifications/SECURITY-MODEL.md": (b"reverse declaration order", b"declaration order"),
            "ROADMAP.md": (b"finished compiler", b"release candidate"),
        }
        for name, (old, new) in edits.items():
            with self.subTest(name=name):
                self.assertIn(old, self.sources[name])
                sources = {**self.sources, name: self.sources[name].replace(old, new, 1)}
                with self.assertRaisesRegex(ValueError, "source content changed"):
                    self.audit(sources=sources)

    def test_checked_roadmap_item_remains_an_obligation(self):
        name, topic = "ROADMAP.md", "DUROS integration"
        unchecked = f"- [ ] {topic}".encode()
        self.assertIn(unchecked, self.sources[name])
        for mark in ("x", "X"):
            with self.subTest(mark=mark):
                new = self.sources[name].replace(unchecked, f"- [{mark}] {topic}".encode(), 1)
                mapping = deepcopy(self.mapping)
                mapping["source_sha256"][name] = hashlib.sha256(new).hexdigest()
                sources = {**self.sources, name: new}
                report = self.audit(mapping, sources)
                self.assertEqual(report["topics"][name], len(mapping["sources"][name]))
                self.assertFalse(report["normative"])
                self.assertFalse(report["publish_allowed"])
                mapping["sources"][name] = [row for row in mapping["sources"][name]
                                            if row["topic"] != topic]
                with self.assertRaisesRegex(ValueError, "indexed topics changed"):
                    self.audit(mapping, sources)

    def test_cannot_link_untracked_development_fixtures(self):
        wrong = deepcopy(self.mapping)
        wrong["sources"]["ROADMAP.md"][0]["draft_profiles"].append("fictional-draft")
        with self.assertRaisesRegex(ValueError, "unknown draft fixtures"):
            self.audit(mapping=wrong)


if __name__ == "__main__":
    unittest.main()
