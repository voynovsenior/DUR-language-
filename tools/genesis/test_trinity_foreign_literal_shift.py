import unittest
import trinity_foreign_literal_shift as s

class ForeignLiteralShift(unittest.TestCase):
    def test_math_boundary_oracle(self):
        for count in range(64):
            factor=2**count;lo,hi=s.MIN//factor,s.MAX//factor
            self.assertEqual(s.math_shift('<<',lo,count),lo*factor)
            self.assertEqual(s.math_shift('<<',hi,count),hi*factor)
            if count:
                with self.assertRaises(ValueError):s.math_shift('<<',lo-1,count)
                with self.assertRaises(ValueError):s.math_shift('<<',hi+1,count)
            for x in s.RIGHT_VALUES:self.assertEqual(s.math_shift('>>',x,count),x>>count)
        for count in (s.MIN,-1,64,s.MAX):
            for op in ('<<','>>'):
                with self.assertRaises(ValueError):s.math_shift(op,1,count)

    def test_corpus_and_exact_mutant(self):
        rows=s.cases()
        self.assertEqual(len({c.name for c in rows}),len(rows))
        self.assertEqual(len({(c.op,c.lhs,c.count) for c in rows}),len(rows))
        self.assertEqual({(c.op,c.count) for c in rows},{(op,n) for op in ('<<','>>') for n in range(64)})
        self.assertTrue(all('value' in s.expect(c) for c in rows))
        changed=[c for c in rows if s.expect(c)!=s.expect(s.altered_case(c,True))]
        self.assertEqual([(c.op,c.lhs,c.count) for c in changed],[('<<',-1,63),('>>',-7,1)])
        self.assertEqual(s.expect(changed[0]),{'value':str(s.MIN)})
        self.assertEqual(s.expect(s.altered_case(changed[0],True)),{'value':str(-(2**62))})

    def test_negative_controls_are_bounded(self):
        for lang in ('rust','python'):
            rows=s.rejection_fragments(lang)
            self.assertEqual(len(rows),147)
            self.assertEqual(len(set(rows)),len(rows))

if __name__=='__main__':unittest.main()
