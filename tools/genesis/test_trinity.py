import unittest
import trinity as t


class OracleTests(unittest.TestCase):
    def test_explicit_semantics(self):
        checked = [('identity', [t.MIN], t.MIN), ('constant', [], 7),
                   ('negate', [t.MIN], None), ('negate', [t.MIN+1], t.MAX),
                   ('add', [t.MIN, -1], None), ('add', [t.MAX, 1], None),
                   ('difference', [0, t.MIN], None), ('difference', [t.MAX, t.MAX], 0),
                   ('product', [t.MIN, -1], None), ('product', [t.MIN, 0], 0),
                   ('square', [3037000499], 9223372030926249001), ('square', [3037000500], None),
                   ('cancel', [t.MAX], None), ('latezero', [t.MAX, 1], None),
                   ('order', [t.MIN, 1], None), ('order', [-1, 2], 2)]
        for name, args, want in checked:
            with self.subTest(name=name, args=args):
                params, tree = t.FUNCS[name]
                try:
                    actual = t.evaluate(tree, dict(zip(params, args)))
                except OverflowError:
                    actual = None
                self.assertEqual(actual, want)

    def test_wire_strict(self):
        self.assertEqual(t.parse_output(b'-2\n0\noverflow\n', 3), [{'value':'-2'}, {'value':'0'}, {'trap':'i64_overflow'}])
        for bad in [b'', b'junk\n', b'02\n', b'-0\n', b'+0\n', b'1\n2\n', str(t.MAX+1).encode()]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                t.parse_output(bad, 1)

    def test_control_and_boundaries(self):
        self.assertNotEqual(t.source(False), t.source(True))
        self.assertEqual(len(set((n,a) for n,a,_ in t.fixtures())), len(t.fixtures()))
        self.assertTrue(any('trap' in exp for _,_,exp in t.fixtures()))

    def test_missing_tool_is_incomplete(self):
        r = t.run_checks('/this/path/does/not/exist', 'unavailable-cc', 'unavailable-rustc')
        self.assertEqual(r['status'], 'incomplete')
        self.assertEqual(r['counts']['observations'], 0)
        self.assertFalse(r['proofs'])


if __name__ == '__main__':
    unittest.main()
