"""Validate the independent shapes of bounded lexical resource fixtures."""
import re
import unittest

import check_resources215 as resource


class CommentResourceFixtures(unittest.TestCase):
    def setUp(self):
        self.items = {name: (files, diagnostic)
                      for name, files, diagnostic in resource.cases()}

    def test_multibyte_block_comment_measures_bytes_not_scalar_count(self):
        for limit in (65_536, 65_537):
            files, failure = self.items[f"utf8-comment-bytes-{limit}"]
            source = files["main.dur"]
            self.assertEqual(len(source), limit)
            self.assertLess(len(source.decode("utf-8")), 65_536)
            self.assertTrue(source.endswith(b"*/"))
            self.assertEqual(failure, None if limit == 65_536 else "source byte limit")

    def test_lexical_token_boundary_excludes_all_comment_bodies(self):
        for limit in (10_000, 10_001):
            files, failure = self.items[f"tokens-amid-comment-trivia-{limit}"]
            source = files["main.dur"]
            stripped = re.sub(rb"/\*.*?\*/", b" ", source)
            tokens = list(re.finditer(rb"[A-Za-z_][A-Za-z_0-9]*|[0-9]+|[^\s]", stripped))
            self.assertEqual(len(tokens), limit)
            self.assertLess(len(source), 65_536)
            self.assertEqual(failure, None if limit == 10_000 else ("token limit", len(source) - 1))

    def test_import_boundary_identifies_original_start_in_bytes(self):
        for limit in (128, 129):
            files, failure = self.items[f"imports-amid-comment-trivia-{limit}"]
            source = files["main.dur"]
            declarations = list(re.finditer(rb"import(?=/\*\*/)", source))
            self.assertEqual(len(declarations), limit)
            self.assertEqual(failure, None if limit == 128 else ("import limit", declarations[-1].start()))


if __name__ == "__main__":
    unittest.main()
