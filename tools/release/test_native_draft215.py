"""Language tranches remain explicitly partial and strictly validated."""
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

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

    def test_windows_checkout_newlines_preserve_all_rule_headings(self):
        import draft_inventory215 as inventory

        for key in sorted(set(d.TRANCHES) | inventory.SPECIAL):
            with self.subTest(key=key):
                doc, definition = read(key)
                unix = inventory.describe(key, doc, definition)
                windows = inventory.describe(key, doc, definition.replace("\n", "\r\n"))
                self.assertEqual(windows, unix)

    def test_diagnostics_require_both_outcomes_and_exact_location_assertions(self):
        doc, definition = read("diagnostic-spans")
        rows = d.tranche("diagnostic-spans", doc, definition)["cases"]
        self.assertEqual({row["entry"] for row in rows}, {"source", "package"})
        for rule, operations in doc["rules"].items():
            self.assertEqual(set(operations), d.CHECKS)
            self.assertEqual({row["operation"] for row in rows if row["rule"] == rule}, d.CHECKS)
        rejects = [row["expected"] for row in rows if row["operation"] == "check-reject"]
        self.assertTrue(all("primary" in row for row in rejects))
        self.assertTrue(any(row["primary"] is None for row in rejects))
        self.assertTrue(any(row["primary"] is not None
                            and row["primary"]["start"] == row["primary"]["end"] for row in rejects))
        self.assertTrue(any(row.get("related") for row in rejects))

        submit = next(r for r in rows if r["operation"] == "check-reject")
        span = submit["expected"].pop("primary")
        with self.assertRaisesRegex(ValueError, "must assert the primary"):
            # This row's optional related-null assertion needs a valid primary.
            related = submit["expected"].pop("related")
            try:
                d.tranche("diagnostic-spans", doc, definition)
            finally:
                submit["expected"]["related"] = related
                submit["expected"]["primary"] = span

        rule = "DUR-DIAGSPAN-BORROW"
        doc["rules"][rule] = ["check-accept"]
        doc["cases"] = [row for row in rows if row["rule"] != rule or row["operation"] == "check-accept"]
        with self.assertRaisesRegex(ValueError, "each diagnostic rule"):
            d.tranche("diagnostic-spans", doc, definition)

    def test_enums_modules_and_sums_require_both_cli_entries_and_negative_cases(self):
        for key in ("generic-enums", "scoped-modules", "standard-sums"):
            with self.subTest(key=key):
                doc, definition = read(key)
                rows = d.tranche(key, doc, definition)["cases"]
                self.assertEqual({x["entry"] for x in rows}, {"source", "package"})
                for ops in doc["rules"].values():
                    self.assertIn("check-reject", ops)
                    self.assertTrue({"check-accept", "native-run"} & set(ops))

    def test_portable_text_requires_host_runtime_and_both_cli_entries(self):
        key = "portable-text"
        doc, definition = read(key)
        rows = d.tranche(key, doc, definition)["cases"]
        self.assertEqual({x["entry"] for x in rows}, {"source", "package"})
        for ops in doc["rules"].values():
            self.assertIn("check-reject", ops)
            self.assertIn("host-runtime", ops)
            self.assertNotIn("native-run", ops)
        self.assertTrue(any(x["operation"] == "host-runtime" and x["expected"]["exit"] == 1 for x in rows))
        indexes = [index for index, row in enumerate(rows) if d.eligible_for_host_batch(row)]
        self.assertGreater(len(indexes), 1)
        self.assertEqual(indexes, list(range(indexes[0], indexes[-1] + 1)))
        first = next(x for x in rows if x["operation"] == "host-runtime")
        first["operation"] = "native-run"
        doc["rules"][first["rule"]].insert(0, "native-run")
        with self.assertRaises(ValueError):
            d.tranche(key, doc, definition)

    def test_scalar_arrays_cover_both_entries_and_checked_runtime_failures(self):
        key = "scalar-arrays"
        doc, definition = read(key)
        rows = d.tranche(key, doc, definition)["cases"]
        self.assertEqual({x["entry"] for x in rows}, {"source", "package"})
        self.assertTrue(any(x["operation"] == "check-reject" for x in rows))
        exits = {x["expected"]["exit"] for x in rows if x["operation"] == "native-run"}
        self.assertEqual(exits, {0, 1})

    def test_receiver_rules_cover_both_entries_and_exact_ownership_rejection(self):
        key = "trait-receivers"
        doc, definition = read(key)
        rows = d.tranche(key, doc, definition)["cases"]
        self.assertEqual({x["entry"] for x in rows}, {"source", "package"})
        self.assertTrue(any(x["operation"] == "native-run" and x["entry"] == "package" for x in rows))
        self.assertTrue(any(x["operation"] == "check-reject" and x["expected"]["stage"] == "ownership"
                            for x in rows))
        for ops in doc["rules"].values():
            self.assertIn("check-reject", ops)
            self.assertTrue({"check-accept", "native-run"}.intersection(ops))

    def test_copy_records_cover_native_and_package_observations(self):
        key = "copy-records"
        doc, definition = read(key)
        rows = d.tranche(key, doc, definition)["cases"]
        self.assertEqual({x["entry"] for x in rows}, {"source", "package"})
        self.assertTrue(any(x["operation"] == "native-run" and x["entry"] == "package" for x in rows))
        exits = {x["expected"]["exit"] for x in rows if x["operation"] == "native-run"}
        self.assertEqual(exits, {0, 1})
        self.assertTrue(any(x["operation"] == "check-reject" and x["rule"] == "DUR-RECORD-NOMINAL" for x in rows))

    def test_projected_loans_cover_scoped_execution_and_exact_ownership_errors(self):
        key = "projected-loans"
        doc, definition = read(key)
        rows = d.tranche(key, doc, definition)["cases"]
        self.assertEqual({x["entry"] for x in rows}, {"source", "package"})
        self.assertTrue(any(x["operation"] == "native-run" and x["entry"] == "package" for x in rows))
        ownership = [x["expected"]["message"] for x in rows
                     if x["operation"] == "check-reject" and x["expected"]["stage"] == "ownership"]
        self.assertTrue(any("DUR-O005" in message for message in ownership))
        self.assertTrue(any("DUR-O002" in message for message in ownership))
        for ops in doc["rules"].values():
            self.assertIn("check-reject", ops)
            self.assertTrue({"check-accept", "native-run"}.intersection(ops))

    def test_projected_arrays_cover_scopes_and_exact_negative_admissions(self):
        key = "projected-arrays"
        doc, definition = read(key)
        rows = d.tranche(key, doc, definition)["cases"]
        self.assertEqual({row["entry"] for row in rows}, {"source", "package"})
        self.assertEqual({row["expected"]["stage"] for row in rows if row["operation"] == "check-reject"},
                         {"load", "ownership", "type"})
        for rule in ("DUR-PARRAY-READ", "DUR-PARRAY-WRITE"):
            self.assertEqual({row["expected"]["exit"] for row in rows
                              if row["rule"] == rule and row["operation"] == "native-run"}, {0, 1})

    def test_shallow_sums_require_each_concrete_scalar_shape_and_both_cli_entries(self):
        key = "shallow-scalar-sums"
        doc, definition = read(key)
        rows = d.tranche(key, doc, definition)["cases"]
        atoms = ("i64", "bool", "f64")
        shapes = {f"scalar-sum-option-{a}" for a in atoms}
        shapes |= {f"scalar-sum-result-{a}-{b}" for a in atoms for b in atoms}
        self.assertEqual(shapes, {row["id"] for row in rows
                                  if row["rule"] == "DUR-ISUM-SHAPE" and row["operation"] == "native-run"})
        self.assertEqual({row["entry"] for row in rows}, {"source", "package"})
        doc["cases"] = [row for row in rows if row["rule"] != "DUR-ISUM-MATCH"
                        or row["operation"] != "check-reject"]
        with self.assertRaises(ValueError):
            d.tranche(key, doc, definition)

    def test_host_batch_preserves_order_and_leaves_package_and_non_host_checks_serial(self):
        def case(i, op, entry):
            return {"id": f"case-{i}", "rule": "DUR-TEST-ORDER",
                    "operation": op, "entry": entry}
        cases = [case(i, "host-runtime", "source") for i in range(17)]
        cases += [case(17, "host-runtime", "package"), case(18, "check-reject", "source"),
                  case(19, "host-runtime", "source"), case(20, "host-runtime", "source")]
        events = []
        record_single = lambda _tool, c, _folder, _env, _empty: events.append(c["id"])
        record_batch = lambda _tool, batch, _root, _work, _env: events.append(
            tuple(c["id"] for c in batch))
        with TemporaryDirectory() as work, patch.object(d.spec, "run_case", side_effect=record_single):
            with patch.object(d, "run_fast_host_group", side_effect=record_batch):
                info = {"cases": cases}
                results = d.execute_draft_batch("dur-next", info, Path(work), {})
        self.assertEqual(results, d.spec.result_list(info))
        self.assertEqual(events, [
            tuple(f"case-{i}" for i in range(16)),
            "case-16", "case-17", "case-18", ("case-19", "case-20"),
        ])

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
