import json
import os
from pathlib import Path
from subprocess import CompletedProcess
import tempfile
import unittest
from unittest.mock import patch

import spec214 as s


class SuiteTests(unittest.TestCase):
    def test_inventory(self):
        groups = s.legacy.matrix(s.legacy.MANIFEST, s.ROOT)
        doc = s.RULE_DOC.read_text(encoding="utf-8")
        self.assertEqual(len(s.linked_rules(groups, doc)), 26)
        for changed in (doc + "\n### `OWN-ALIAS`\n", doc.replace("### `NUM-DIV`", "### `MISSING`")):
            with self.assertRaises(ValueError):
                s.linked_rules(groups, changed)
        groups[0]["cases"].pop()
        with self.assertRaises(ValueError):
            s.linked_rules(groups, doc)

    def test_diagnostic_metadata(self):
        old = dict(severity="error", message="incorrect")
        new = dict(old, stage="ownership", code="DUR-E-OWNERSHIP")
        s.legacy.validate_diagnostic_fields(old)
        s.legacy.validate_diagnostic_fields(new, "ownership")
        for bad, stage in [(old, "ownership"), (new, "load"), (dict(new, code="DUR-E-LOAD"), None),
                           (dict(new, stage=[]), None), (dict(old, stage="load"), None)]:
            with self.assertRaises(ValueError):
                s.legacy.validate_diagnostic_fields(bad, stage)

    def test_ownership_ranges_extend_but_do_not_weaken_diagnostic_contract(self):
        access = dict(file="lib/source.dur", start=20, end=28)
        loan = dict(file="lib/source.dur", start=8, end=12)
        report = dict(severity="error", message="f: DUR-O002: conflicting access",
                      stage="ownership", code="DUR-E-OWNERSHIP", primary=access, related=loan)
        for case in (report, dict(report, message="f: DUR-O001: use after move"),
                     dict(report, message="f: DUR-O006: use before initialization")):
            s.legacy.validate_diagnostic_fields(case, "ownership")
        partial = dict(report)
        del partial["related"]
        for invalid in (partial, dict(report, message="not an ownership conflict"),
                        dict(report, message="f: DUR-O003: unsupported paired cause"),
                        dict(report, message="f: XDUR-O001: not an ownership code"),
                        dict(report, primary=dict(access, start=True)),
                        dict(report, primary=dict(access, start=28)),
                        dict(report, primary=dict(access, file="../source.dur")),
                        dict(report, primary=dict(access, file="elsewhere.dur")),
                        dict(report, stage="type", code="DUR-E-TYPE")):
            with self.assertRaises(ValueError):
                s.legacy.validate_diagnostic_fields(invalid)

    def test_type_primary_range_is_optional_and_not_a_relaxed_ownership_pair(self):
        at = dict(file="lib/source.dur", start=20, end=28)
        report = dict(severity="error", message="f: unknown variable: missing",
                      stage="type", code="DUR-E-TYPE", primary=at)
        s.legacy.validate_diagnostic_fields(report, "type")
        for bad in (dict(report, related=at),
                    dict(report, primary=dict(at, end=65537)),
                    dict(report, primary=dict(at, file="C:/source.dur")),
                    dict(report, stage="ownership", code="DUR-E-OWNERSHIP")):
            with self.assertRaises(ValueError):
                s.legacy.validate_diagnostic_fields(bad)

    def test_load_location_is_a_single_scalar_or_eof_and_never_a_loan(self):
        for start, end in [(0, 1), (12, 16), (65536, 65536)]:
            s.legacy.validate_diagnostic_fields(
                dict(severity="error", message="syntax error", stage="load",
                     code="DUR-E-LOAD", primary=dict(file="nested/body.dur", start=start, end=end)),
                "load",
            )
        at = dict(file="main.dur", start=20, end=24)
        good = dict(severity="error", message="syntax error", stage="load",
                    code="DUR-E-LOAD", primary=at)
        for bad in (dict(good, related=at),
                    dict(good, primary=dict(at, end=25)),
                    dict(good, primary=dict(at, start=25)),
                    dict(good, primary=dict(at, start=True)),
                    dict(good, primary=dict(at, file="../main.dur")),
                    dict(good, stage="profile", code="DUR-E-PROFILE")):
            with self.assertRaises(ValueError):
                s.legacy.validate_diagnostic_fields(bad)

    def test_fixture_ids_cannot_be_counted_twice(self):
        groups = s.legacy.matrix(s.legacy.MANIFEST, s.ROOT)
        doc = s.RULE_DOC.read_text(encoding="utf-8")
        with patch.object(s, "FRONTEND_CHECKS", s.FRONTEND_CHECKS + [s.FRONTEND_CHECKS[0]]):
            with self.assertRaisesRegex(ValueError, "IDs must be unique"):
                s.linked_rules(groups, doc)

    def test_exact_frontend_diagnostics_accept_separators_but_reject_wrong_sites(self):
        msg = "main.dur: byte 19: import lib.bug: lib/bug.dur: byte 54: expected expression"
        def report(message, stage="load"):
            return CompletedProcess([], 1, json.dumps({"ok": False, "diagnostic": {
                "message": message, "severity": "error", "stage": stage,
                "code": s.legacy.DIAGNOSTIC_CODES[stage],
            }}), "")
        with tempfile.TemporaryDirectory() as name:
            path = Path(name)
            trial = ("dur-next", path, dict(os.environ), path, "broken", (msg,), "load")
            with patch.object(s, "invoke", return_value=report(msg.replace("/", "\\"))):
                s.isolated_checker(*trial, exact=True)
            for false_hit in [report(msg.replace("byte 54", "byte 53")), report("expected expression"),
                              report(msg, "type")]:
                with patch.object(s, "invoke", return_value=false_hit):
                    with self.assertRaises(ValueError):
                        s.isolated_checker(*trial, exact=True)

    def test_signed_oracle(self):
        self.assertEqual(s.trunc_div(-7, 3), -2)
        self.assertEqual(s.trunc_div(7, -3), -2)
        self.assertEqual(s.trunc_div(-7, -3), 2)
        self.assertEqual(s.arithmetic_oracle().count("mismatches += pair"), 152)

    def test_traps_must_not_accept_infrastructure_failures(self):
        for rc, err in [(1, "compiler error: addition overflow"), (0, "DUR: arithmetic trap: addition overflow"),
                        (1, "DUR: arithmetic trap: division by zero")]:
            with self.assertRaises(ValueError):
                s.check_runtime(CompletedProcess([], rc, "", err), None, "addition overflow")
        s.check_runtime(CompletedProcess([], 1, "", "DUR: arithmetic trap: addition overflow\n"), None, "addition overflow")

    def test_isolated_reject_does_not_count_missing_cargo(self):
        with tempfile.TemporaryDirectory() as name:
            path = Path(name)
            with patch.object(s, "invoke", return_value=CompletedProcess([], 1,
                '{"ok":false,"diagnostic":{"severity":"error","message":"could not start host cargo for checking borrow"}}', "")) as call:
                with self.assertRaises(ValueError):
                    s.isolated_checker("dur-next", path, dict(os.environ), path, "return 0;", ("borrow",))
                self.assertEqual(call.call_args.args[2]["PATH"], str(path))

    def test_mismatch_and_process_failure_are_visible(self):
        def fail():
            raise ValueError("invalid result")
        self.assertFalse(s.record("NUM-DIV", "wrong", "native", fail)["passed"])
        with self.assertRaises(ValueError):
            s.check_runtime(CompletedProcess([], 0, "expected\nextra\n", ""), "expected", None)

if __name__ == "__main__":
    unittest.main()
