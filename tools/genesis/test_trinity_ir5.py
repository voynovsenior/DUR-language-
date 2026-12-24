import unittest
import trinity_ir5 as t


class DivisionTests(unittest.TestCase):
    def test_signed(self):
        for x,y,q,r in [(7,-3,-2,1),(-7,3,-2,-1),(-7,-3,2,-1),(7,3,2,1)]:
            self.assertEqual(t.qr(x,y),(q,r))
        for x in t.EDGES:
            for y in t.EDGES:
                if y==0 or (x,y)==(t.t.MIN,-1):
                    continue
                q,r=t.qr(x,y)
                self.assertEqual(q*y+r,x)
                self.assertLess(abs(r),abs(y))
                self.assertTrue(r==0 or (r<0)==(x<0))

    def test_traps_and_laziness(self):
        for name in ['quotient','remainder']:
            with self.assertRaises(ZeroDivisionError): t.reference(name,1,0)
            with self.assertRaises(OverflowError): t.reference(name,t.t.MIN,-1)
        with self.assertRaises(ZeroDivisionError): t.reference('firstzero',t.t.MAX,0)
        with self.assertRaises(OverflowError): t.reference('firstoverflow',t.t.MAX,0)
        self.assertEqual(t.reference('lazy',t.t.MIN,-1),73)
        self.assertEqual(t.reference('lazy',t.t.MIN,0),42)

    def test_vectors(self):
        rows=t.cases()
        self.assertEqual(len(rows),726)
        self.assertEqual(len(set((n,a) for n,a,_ in rows)),726)
        for lang in ['dur','c','rust']:
            self.assertNotEqual(t.source(lang,False),t.source(lang,True))


if __name__=='__main__':
    unittest.main()
