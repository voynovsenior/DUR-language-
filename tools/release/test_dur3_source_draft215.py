"""Fail-closed tests for the development-only transaction source inventory."""
import unittest

import dur3_source_draft215 as d


def source():
    return d.p.parse(d.FIXTURES.read_bytes()), d.DOC.read_text(encoding="utf-8")


class PortableSourceTranche(unittest.TestCase):
    def test_inventory_contains_expected_sides_and_exact_receipt_modes(self):
        raw, doc = source()
        rows = d.inventory(raw, doc)
        steps = [step for row in rows for step in row["steps"]]
        receipts = [step["receipt"] for step in steps if step["receipt"]]
        self.assertEqual({r["profile"] for r in receipts}, {d.ARGS, d.ORDINARY})
        self.assertTrue(any(step["state"] == "previous" for step in steps))
        self.assertTrue(any(r["outcome"] == "rolled_back" for r in receipts))
        self.assertTrue(any(step["error"] and "read-only DUR3 argument" in step["error"] for step in steps))

    def test_independent_signed_little_endian_state_codec(self):
        self.assertEqual(d.snapshot([]).hex(), "4433533100000000")
        self.assertEqual(d.snapshot([d.MIN, d.MAX]).hex(), "44335331020000000000000000000080ffffffffffffff7f")

    def test_cannot_publish_or_insert_legacy_verbs(self):
        raw, doc = source()
        raw["complete"] = True
        with self.assertRaises(ValueError):
            d.inventory(raw, doc)
        raw, doc = source()
        raw["cases"][0]["legacy"]["run-dur3-batch"] = "DUR: not part of this tranche\n"
        with self.assertRaises(ValueError):
            d.inventory(raw, doc)

    def test_rollback_cannot_publish_or_feed_replay(self):
        raw, doc = source()
        step = next(s for row in raw["cases"] for s in row["steps"]
                    if s["receipt"] and s["receipt"]["outcome"] == "rolled_back")
        step["after"] = [42]
        with self.assertRaises(ValueError):
            d.inventory(raw, doc)
        raw, doc = source()
        first = next(row["steps"][0] for row in raw["cases"] if row["steps"])
        first["state"] = "previous"
        with self.assertRaises(ValueError):
            d.inventory(raw, doc)

    def test_receipt_must_keep_exact_shape_and_return_encoding(self):
        raw, doc = source()
        commit = next(s["receipt"] for row in raw["cases"] for s in row["steps"]
                      if s["receipt"] and s["receipt"]["profile"] == d.ARGS and s["receipt"]["outcome"] == "committed")
        commit["value"] = int(commit["value"])
        with self.assertRaises(ValueError):
            d.inventory(raw, doc)


if __name__ == "__main__":
    unittest.main()
