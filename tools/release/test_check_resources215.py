"""Validate independent shapes of bounded compiler resource fixtures."""
import re
import unittest

import check_resources215 as resource


class SourceResourceFixtures(unittest.TestCase):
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

    def test_expression_height_parsing_depth_and_total_ast_size_are_distinct(self):
        for count in (63, 64):
            files, failure = self.items[f"expression-height-{count + 1}"]
            source = files["main.dur"]
            self.assertEqual(source.count(b"+"), count)
            self.assertEqual(failure, None if count == 63 else
                             ("expression tree depth limit", source.rindex(b"+")))

            files, failure = self.items[f"parser-expression-nesting-{count}"]
            source = files["main.dur"]
            self.assertEqual(source.count(b"(") - 1, count)
            self.assertEqual(source.count(b"1"), 1)
            self.assertEqual(failure, None if count == 63 else
                             ("expression nesting limit", source.index(b"1")))

        files, failure = self.items["balanced-expression-1023-nodes"]
        source = files["main.dur"]
        depth = height = 0
        for byte in source:
            depth += int(byte == ord("(")) - int(byte == ord(")"))
            height = max(height, depth)
        self.assertEqual(depth, 0)
        self.assertEqual(height, 9)
        self.assertEqual(source.count(b"+") + source.count(b"1"), 1023)
        self.assertIsNone(failure)


if __name__ == "__main__":
    unittest.main()
