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
