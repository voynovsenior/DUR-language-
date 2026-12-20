import unittest

import project_overlay_oracle215 as oracle


class OverlayOracleTests(unittest.TestCase):
    def test_graph_corpus_changes_each_source_without_touching_originals(self):
        revisions = list(oracle.cases())
        self.assertEqual(len(revisions), 168)
        self.assertEqual(len({tuple(revision.items()) for revision in revisions}), 168)
        for name in oracle.BASE:
            self.assertTrue(all(revision[name] != oracle.BASE[name] for revision in revisions))

    def test_frame_counts_utf8_bytes_and_has_no_separator_after_payload(self):
        actual = oracle.wire([("lib/a.dur", "🦀\n".encode()), ("main.dur", b"42")])
        self.assertEqual(actual, b"DUR-OVERLAY-1\nlib/a.dur\t5\n" + "🦀\n".encode() + b"main.dur\t2\n42")


if __name__ == "__main__":
    unittest.main()
