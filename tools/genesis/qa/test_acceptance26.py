import unittest
import acceptance26 as a

class MixedGoOracle(unittest.TestCase):
    def test_exact_value_types(self):
        self.assertFalse(a.same(True,1))
        self.assertEqual(a.value({'profile':'genesis-typed-vm-v1','outcome':'returned','value':{'int':str(a.MIN)}}),a.MIN)
        self.assertIs(a.value({'profile':'genesis-typed-vm-v1','outcome':'returned','value':{'bool':False}}),False)

    def test_go_precedence_differs_from_python(self):
        self.assertEqual(a.oracle('clearcompose',(1,2,3)),(1|2)^(3&~1))
        witnesses=[r for r in a.cases() if r.name=='bitmix' and r.result!=(r.args[0]|(r.args[1]^(~r.args[2]&r.args[1])))]
        self.assertGreater(len(witnesses),0)
        self.assertEqual(a.oracle('literalprec',()),2)
        self.assertEqual(a.oracle('constants',()),-36)

    def test_signed_bitclear_and_limits(self):
        self.assertEqual(a.oracle('clearbits',(a.MIN,-1)),0)
        self.assertEqual(a.oracle('clearbits',(-1,a.MAX)),a.MIN)
        self.assertEqual(a.oracle('invert',(a.MIN,)),a.MAX)
        self.assertEqual(a.oracle('minlit',()),a.MIN)
        self.assertEqual(a.oracle('maxlit',()),a.MAX)
        self.assertEqual(a.oracle('pluslit',()),42)

    def test_fixed_corpus_and_mutation(self):
        rows=a.cases();subset=a.representative(rows)
        self.assertEqual(len(rows),3338)
        self.assertEqual(len({(r.name,r.args) for r in rows}),3338)
        self.assertEqual(sum(not a.same(r.result,a.oracle(r.name,r.args,True)) for r in rows),106)
        self.assertEqual(len(subset),57)
        self.assertEqual(sum(not a.same(r.result,a.oracle(r.name,r.args,True)) for r in subset),4)
        self.assertEqual(set(r.name for r in subset),set(r.name for r in rows))

if __name__=='__main__':unittest.main()
