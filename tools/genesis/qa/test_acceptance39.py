import unittest
import acceptance39 as q
class CMutationOracle(unittest.TestCase):
    def test_signed_c_quotient(self):
        self.assertEqual(q.calc('div',-7,3),-2)
        self.assertEqual(q.calc('rem',-7,3),-1)
        self.assertEqual(q.calc('div',7,-3),-2)
        self.assertEqual(q.calc('rem',7,-3),1)
        with self.assertRaises(ValueError):q.calc('rem',q.a.MIN,-1)
    def test_portable_shift(self):
        self.assertEqual(q.calc('shl',0,63),0)
        self.assertEqual(q.calc('shr',q.a.MAX,63),0)
        for op,x,y in [('shl',-1,1),('shr',-1,1),('shl',1,63),('shr',1,64),('add',q.a.MAX,1)]:
            with self.assertRaises(ValueError):q.calc(op,x,y)
    def test_corpus_and_mutant(self):
        good,bad=q.corpus();self.assertTrue(good and bad)
        self.assertTrue(any(r[4]!=r[6] for r in good))
        self.assertEqual(len({r[0] for r in good}),len(good))
if __name__=='__main__':unittest.main()
