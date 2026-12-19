"""Strict validation of the development-only interface fixture inventory."""
import unittest

import module_interfaces215 as suite


def source():
    return suite.p.parse(suite.FIXTURES.read_bytes()), suite.DOC.read_text(encoding="utf-8")


class InterfaceTranche(unittest.TestCase):
    def test_exact_inventory_exercises_all_boundaries(self):
        raw, definition = source()
        rows = suite.inventory(raw, definition)
        self.assertEqual({row["args"][0] for row in rows}, suite.COMMANDS)
        self.assertTrue(any(row["expected"]["stdout"] == "OK (interface check only)\n" for row in rows))
        self.assertTrue(any(row["args"][0] == "emit-rust" and row["expected"]["exit"] == 1 for row in rows))

    def test_cannot_pass_arbitrary_verbs_paths_or_untracked_inputs(self):
        for verb, path in [("run", "provider.dur"), ("emit-interface", "../escape.dur"),
                           ("emit-interface", "untracked.dur"), ("emit-interface", "--version")]:
            with self.subTest(verb=verb, path=path):
                raw, definition = source()
                raw["cases"][0]["args"] = [verb, path]
                with self.assertRaises(ValueError):
                    suite.inventory(raw, definition)

    def test_requires_positive_and_negative_evidence_for_each_rule(self):
        raw, definition = source()
        raw["cases"] = [row for row in raw["cases"]
                        if row["rule"] != "DUR-INTERFACE-PROVIDER" or row["expected"]["exit"] != 1]
        with self.assertRaises(ValueError):
            suite.inventory(raw, definition)

    def test_cannot_mark_partial_as_stable(self):
        raw, definition = source()
        raw["complete"] = True
        with self.assertRaises(ValueError):
            suite.inventory(raw, definition)


if __name__ == "__main__":
    unittest.main()
