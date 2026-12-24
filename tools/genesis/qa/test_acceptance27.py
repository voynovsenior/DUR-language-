import unittest
import acceptance27 as a

class SignedAndDpmOracle(unittest.TestCase):
    def test_exact_value_types(self):
        self.assertFalse(a.same(True,1))
        self.assertEqual(a.value({'profile':'genesis-typed-vm-v1','outcome':'returned','value':{'int':str(a.MIN)}}),a.MIN)
        self.assertIs(a.value({'profile':'genesis-typed-vm-v1','outcome':'returned','value':{'bool':False}}),False)

    def test_bitwise_signed_and_precedence(self):
        self.assertEqual(a.oracle('invert',(a.MIN,)),a.MAX)
        self.assertEqual(a.oracle('clearbits',(-1,a.MAX)),a.MIN)
        self.assertEqual(a.oracle('literalprec',()),7)
        self.assertEqual(a.oracle('constants',()),-36)
        witnesses=[r for r in a.cases() if r.name=='bitmix' and r.result!=((r.args[0]|r.args[1])^(~r.args[2]&r.args[1]))]
        self.assertGreater(len(witnesses),0)
        self.assertEqual(a.c_arg(a.MIN),'INT64_MIN')

    def test_fixed_corpus_and_mutation(self):
        rows=a.cases();subset=a.representative(rows)
        self.assertEqual(len(rows),1387)
        self.assertEqual(len({(r.name,r.args) for r in rows}),1387)
        self.assertEqual(sum(not a.same(r.result,a.oracle(r.name,r.args,True)) for r in rows),64)
        self.assertEqual(len(subset),54)
        self.assertEqual(sum(not a.same(r.result,a.oracle(r.name,r.args,True)) for r in subset),4)
        self.assertEqual(set(r.name for r in rows),set(r.name for r in subset))
        self.assertIn('return a | b;',a.mutated(a.C,'c'))
        self.assertIn('{a | b}',a.mutated(a.RUST,'rust'))

    def test_manifest_canonical_bytes(self):
        self.assertEqual(a.project_manifest('multi'),b'DURPROJECT 3\nname multi\nversion 0.1.0\nprofile typed\nentry main.dur\nmodule lib.dur\nmodule util.dur\n')
        self.assertEqual(a.sha(b''),'e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855')

if __name__=='__main__':unittest.main()
