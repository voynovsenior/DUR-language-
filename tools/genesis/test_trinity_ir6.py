import unittest
import trinity_ir6 as s

class BitwiseTests(unittest.TestCase):
    def test_signed_digit_oracle(self):
        for x in s.EDGES:
            self.assertEqual(s.bits('not',x), -x-1)
            for y in s.EDGES:
                self.assertEqual(s.bits('and',x,y),x&y)
                self.assertEqual(s.bits('or',x,y),x|y)
                self.assertEqual(s.bits('xor',x,y),x^y)
                self.assertEqual(s.reference('nestedmask',x,y),x|y)

    def test_values_and_lazy_traps(self):
        self.assertEqual(s.reference('bnot',s.t.MIN),s.t.MAX)
        self.assertEqual(s.reference('lazy',s.t.MIN,0),s.t.MAX)
        self.assertEqual(s.reference('lazy',0,0),7)
        with self.assertRaises(OverflowError):s.reference('firstoverflow',s.t.MAX,0)
        with self.assertRaises(ZeroDivisionError):s.reference('firstzero',s.t.MAX,0)
        with self.assertRaises(OverflowError):s.reference('lazy',s.t.MIN,-1)

    def test_mutant_exact_alternative(self):
        rows=s.cases()
        self.assertEqual(len(rows),1100)
        self.assertEqual(len({(n,a) for n,a,_ in rows}),1100)
        for n,args,base in rows:
            want=s.expected(n,args,mutant=True)
            self.assertEqual(base!=want, n in ('bxor','callbit') and args[0]&args[1]!=0)
        for lang in ('dur','c','rust'):
            self.assertNotEqual(s.source(lang,False),s.source(lang,True))

if __name__=='__main__':unittest.main()
