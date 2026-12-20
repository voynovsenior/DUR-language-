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


    def test_record_depth_is_chain_length_not_leaf_cells(self):
        for direction in ("fresh", "cached"):
            for levels in (8, 9):
                files, failure = self.items[f"record-depth-{direction}-{levels}"]
                fields = dict(re.findall(rb"struct (R[0-9]+) \{(R[0-9]+|int) field;\}",
                                         files["main.dur"]))
                root, = set(fields) - set(fields.values())
                self.assertEqual(root, min(fields) if direction == "fresh" else max(fields))
                cursor, visited = root, set()
                while cursor in fields and cursor not in visited:
                    visited.add(cursor)
                    cursor = fields[cursor]
                self.assertEqual(cursor, b"int")
                self.assertEqual(len(visited), levels)
                self.assertEqual(visited, set(fields))
                self.assertEqual(failure, None if levels == 8 else
                                 resource.TypedFailure("exceeds 8 record levels"))

    def test_declaration_counts_vary_only_the_named_dimension(self):
        for limit in (32, 33):
            source, failure = self.items[f"record-field-count-{limit}"]
            self.assertEqual(len(re.findall(rb"int f[0-9]+;", source["main.dur"])), limit)
            if limit == 33:
                self.assertIsInstance(failure, resource.TypedFailure)
            else:
                self.assertIsNone(failure)
            source, failure = self.items[f"enum-variant-count-{limit}"]
            variants = list(re.finditer(rb"\bV[0-9]+\b", source["main.dur"]))
            self.assertEqual(len(variants), limit)
            self.assertEqual(failure, None if limit == 32 else
                             ("too many enum variants (max 32)", variants[-1].start()))

        for size in (256, 257):
            source, failure = self.items[f"record-transitive-cell-count-{size}"]
            data = source["main.dur"]
            child_width, = re.findall(rb"int\[([0-9]+)\] data;", data)
            members = len(re.findall(rb"Grain [a-z];", data))
            self.assertEqual(int(child_width) * members + data.count(b"bool extra;"), size)
            self.assertEqual(members, 4)
            self.assertEqual(isinstance(failure, resource.TypedFailure), size == 257)

        for count in (8, 9):
            files, failure = self.items[f"enum-payload-count-{count}"]
            data = files["main.dur"]
            payload = re.search(rb"Data\(([^)]+)\)", data)
            self.assertEqual(len(payload[1].split(b",")), count)
            self.assertEqual(failure, None if count == 8 else
                             ("too many enum payload types (max 8)", payload.end(1) - 4))
            files, failure = self.items[f"tuple-literal-item-count-{count}"]
            data = files["main.dur"]
            sequence = re.search(rb"value=\(([^)]+)\)", data)
            self.assertEqual(len(sequence[1].split(b",")), count)
            self.assertEqual(failure, None if count == 8 else
                             ("tuple literal exceeds 8 items", sequence.end(1) - 1))

    def test_array_boundaries_separate_declaration_from_literal(self):
        for size in (0, 1, 64, 65):
            files, failure = self.items[f"array-type-length-{size}"]
            annotation = re.search(rb"int\[(\d+)\] cells", files["main.dur"])
            self.assertEqual(int(annotation[1]), size)
            self.assertEqual(failure, None if 1 <= size <= 64 else
                             ("array length must be a decimal integer in 1..=64", annotation.start(1)))
            files, failure = self.items[f"array-literal-length-{size}"]
            assignment = re.search(rb"int\[(\d+)\] v=(\[)([0-9,]*)\];", files["main.dur"])
            self.assertEqual(int(assignment[1]), max(1, min(64, size)))
            items = list(re.finditer(rb"\d+", assignment[3]))
            self.assertEqual(len(items), size)
            if not items:
                self.assertEqual(failure, ("array literal cannot be empty", assignment.start(2)))
            elif len(items) > 64:
                self.assertEqual(failure, ("array literal length exceeds 64",
                                           assignment.start(3) + items[64].start()))
            else:
                self.assertIsNone(failure)


if __name__ == "__main__":
    unittest.main()
