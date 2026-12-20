import re
import unittest

from check_session215 import LARGE_STATEMENTS_PER_FILE, make_large_corpus, project_frame
from edit_workload215 import ENTRY, PROVIDER, changed


class CheckSessionCorpus(unittest.TestCase):
    def test_large_fixture_uses_real_assignment_lines_within_source_limits(self):
        base, _, _ = make_large_corpus()
        self.assertEqual(len(base), 51)
        self.assertLess(sum(map(len, base.values())), 1_048_576)
        self.assertTrue(all(len(data) < 65_536 for data in base.values()))
        counts = {name: len(re.findall(rb"^a\+=\d;\n", source, re.MULTILINE))
                  for name, source in base.items() if name != ENTRY}
        self.assertEqual(set(counts.values()), {LARGE_STATEMENTS_PER_FILE})
        self.assertEqual(sum(counts.values()), 100_000)

    def test_overlay_frame_contains_only_changed_files_and_byte_lengths(self):
        base = {"main.dur": b"saved", "lib/a.dur": b"saved2"}
        new = {**base, "lib/a.dur": "🦀\n".encode()}
        self.assertEqual(project_frame(base, new), b"DUR-OVERLAY-1\nlib/a.dur\t5\n" + "🦀\n".encode())
        self.assertEqual(project_frame(base, base), b"DUR-OVERLAY-1\n")

    def test_large_edits_modify_only_the_intended_sources(self):
        base, body, signature = make_large_corpus()
        stale = {**body, PROVIDER: signature[PROVIDER]}
        self.assertEqual(changed(base, body), [PROVIDER])
        self.assertEqual(changed(body, stale), [PROVIDER])
        self.assertEqual(changed(stale, signature), [ENTRY])
        self.assertIn(b"bias(int n,int delta)", stale[PROVIDER])
        self.assertIn(b"settings.bias(total)", stale[ENTRY])
        self.assertIn(b"settings.bias(total,3)", signature[ENTRY])


if __name__ == "__main__":
    unittest.main()
