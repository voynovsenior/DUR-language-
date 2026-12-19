"""Native tranches remain explicitly partial and strictly validated."""
import unittest

import native_draft215 as d


def read(key):
    path = d.spec.ROOT / "docs" / "specification" / ("DUR-2.1.5-" + key + ".md")
    return d.p.parse(path.with_name(path.stem + "-cases.json").read_bytes()), path.read_text(encoding="utf-8")


class NativeTranches(unittest.TestCase):
    def test_tracked_tranches_use_distinct_ids_and_validate(self):
        seen = set()
        for key in d.TRANCHES:
            doc, definition = read(key)
            rows = d.tranche(key, doc, definition)["cases"]
            ids = {x["id"] for x in rows}
            self.assertFalse(seen & ids)
            seen.update(ids)
            self.assertTrue(rows)

    def test_enums_and_modules_require_both_cli_entries_and_negative_cases(self):
        for key in ("generic-enums", "scoped-modules"):
            with self.subTest(key=key):
                doc, definition = read(key)
                rows = d.tranche(key, doc, definition)["cases"]
                self.assertEqual({x["entry"] for x in rows}, {"source", "package"})
                for ops in doc["rules"].values():
                    self.assertIn("check-reject", ops)
                    self.assertTrue({"check-accept", "native-run"} & set(ops))

    def test_missing_cases_and_unmatched_definition_fail_closed(self):
        doc, definition = read("generic-enums")
        with self.assertRaises(ValueError):
            d.tranche("generic-enums", doc, definition + "\n### `DUR-GENUM-EXTRA`\n")
        doc["cases"] = [c for c in doc["cases"] if c["rule"] != "DUR-GENUM-MATCH"]
        with self.assertRaises(ValueError):
            d.tranche("generic-enums", doc, definition)

    def test_partial_cannot_impersonate_stable(self):
        doc, definition = read("generic-enums")
        doc["complete"] = True
        with self.assertRaises(ValueError):
            d.tranche("generic-enums", doc, definition)


if __name__ == "__main__":
    unittest.main()
