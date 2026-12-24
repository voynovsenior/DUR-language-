import unittest
import trinity_ir3 as t

class BranchTests(unittest.TestCase):
    def test_signed_comparisons(self):
        for name,expected in [('cmpeq',-29),('cmpne',137),('cmplt',137),('cmple',137),('cmpgt',-29),('cmpge',-29)]:
            with self.subTest(name=name): self.assertEqual(t.invoke(name,[t.MIN,t.MAX]),expected)
        for name,expected in [('cmpeq',137),('cmpne',-29),('cmplt',-29),('cmple',137),('cmpgt',-29),('cmpge',137)]:
            with self.subTest(name=name): self.assertEqual(t.invoke(name,[t.MIN,t.MIN]),expected)

    def test_lazy_arms_and_eager_condition(self):
        self.assertEqual(t.invoke('armtrue',[1,t.MIN]),42)
        self.assertEqual(t.invoke('armfalse',[1,t.MIN]),42)
        for name,args in [('armtrue',[0,t.MIN]),('armfalse',[0,t.MIN]),('condleft',[t.MAX,0]),
                          ('condright',[0,t.MIN]),('bindfirst',[t.MAX,0])]:
            with self.subTest(name=name), self.assertRaises(OverflowError): t.invoke(name,args)

    def test_branch_call_and_control(self):
        self.assertEqual(t.invoke('constantbranch',[]),49)
        self.assertEqual(t.invoke('callbranch',[-1,1]),138)
        self.assertEqual(t.invoke('callbranch',[1,-1]),-28)
        self.assertNotEqual(t.source(),t.source(True))
        self.assertIn('if (y < x)',t.source(True))
        self.assertIn('return 321; } else { return 123;',t.source(True))

if __name__=='__main__': unittest.main()
