import unittest
import trinity_ir7 as s

class ShiftTests(unittest.TestCase):
    def test_signed_math_all_counts(self):
        for x in s.DIRECT_LHS:
            for n in range(64):
                want=x*(2**n)
                if s.t.MIN<=want<=s.t.MAX:
                    self.assertEqual(s.left(x,n),want)
                else:
                    with self.assertRaises(OverflowError):s.left(x,n)
                self.assertEqual(s.right(x,n),x>>n)
        self.assertEqual(s.left(-1,63),s.t.MIN)
        self.assertEqual(s.left(0,63),0)
        self.assertEqual(s.right(-3,1),-2)
        self.assertEqual(s.right(s.t.MIN,63),-1)
        self.assertEqual(s.right(s.t.MAX,63),0)

    def test_invalid_and_eager_order(self):
        for n in (s.t.MIN,-2,-1,64,65,s.t.MAX):
            for x in s.DIRECT_LHS:
                with self.assertRaises(s.InvalidShift):s.left(x,n)
                with self.assertRaises(s.InvalidShift):s.right(x,n)
        with self.assertRaises(OverflowError):s.reference('leftfirst',s.t.MAX,0)
        with self.assertRaises(ZeroDivisionError):s.reference('leftfirst',0,0)
        with self.assertRaises(OverflowError):s.reference('countfirst',0,s.t.MAX)
        with self.assertRaises(ZeroDivisionError):s.reference('divfirst',1,0)
        with self.assertRaises(s.InvalidShift):s.reference('divfirst',1,-1)
        with self.assertRaises(OverflowError):s.reference('divfirst',s.t.MIN,-1)
        self.assertEqual(s.reference('guard',0,64),42)
        self.assertEqual(s.reference('guard',s.t.MAX,-1),73)

    def test_exact_mutant(self):
        rows=s.cases()
        self.assertEqual(len(rows),1772)
        self.assertEqual(len({(n,a) for n,a,_ in rows}),1772)
        changes=0
        for n,args,base in rows:
            want=s.expected(n,args,True)
            altered=n in ('right','callright') and args[0]<0 and 1<=args[1]<=63
            self.assertEqual(base!=want,altered)
            changes+=altered
        self.assertGreater(changes,0)
        self.assertIn('~((-1) << (64 - y))',s.source(True))
        self.assertNotEqual(s.source(),s.source(True))

if __name__=='__main__': unittest.main()
