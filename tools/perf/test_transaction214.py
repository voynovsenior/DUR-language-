import json
from pathlib import Path
import tempfile
import unittest

import transaction214 as bench


class TransactionBenchmarkTests(unittest.TestCase):
    def test_wire_and_receipts(self):
        with tempfile.TemporaryDirectory() as tmp:
            before, after = (Path(tmp) / s for s in ('before', 'after'))
            before.write_bytes(bench.snapshot(bench.BEFORE))
            bench.validate(json.dumps(bench.ROLLBACK), bench.ROLLBACK, before, after)
            after.write_bytes(bench.snapshot(bench.AFTER))
            bench.validate(json.dumps(bench.COMMIT), bench.COMMIT, before, after)
            with self.assertRaisesRegex(ValueError, 'rollback published'):
                bench.validate(json.dumps(bench.ROLLBACK), bench.ROLLBACK, before, after)
            before.write_bytes(b'changed')
            with self.assertRaisesRegex(ValueError, 'input snapshot changed'):
                bench.validate(json.dumps(bench.COMMIT), bench.COMMIT, before, after)

    def test_wrong_typed_or_duplicate_receipt_fails_before_timing_counts(self):
        with tempfile.TemporaryDirectory() as tmp:
            before, after = (Path(tmp) / s for s in ('before', 'after'))
            before.write_bytes(bench.snapshot(bench.BEFORE))
            for bad in (dict(bench.ROLLBACK, trap=True), dict(bench.ROLLBACK, pc=11),
                        dict(bench.ROLLBACK, duration=0)):
                with self.assertRaisesRegex(ValueError, 'unexpected transaction receipt'):
                    bench.validate(json.dumps(bad), bench.ROLLBACK, before, after)
            with self.assertRaisesRegex(ValueError, 'duplicate'):
                bench.validate(json.dumps(bench.ROLLBACK)[:-1] + ', "trap": 1}',
                               bench.ROLLBACK, before, after)

    def test_missing_or_wrong_commit_bytes_are_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            before, after = (Path(tmp) / s for s in ('before', 'after'))
            before.write_bytes(bench.snapshot(bench.BEFORE))
            for contents in (None, b'', bench.snapshot(bench.BEFORE)):
                if contents is not None:
                    after.write_bytes(contents)
                with self.assertRaisesRegex(ValueError, 'wrong published snapshot'):
                    bench.validate(json.dumps(bench.COMMIT), bench.COMMIT, before, after)


if __name__ == '__main__':
    unittest.main()
