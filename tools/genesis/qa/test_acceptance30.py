import unittest
import acceptance30 as r
import acceptance30_c as c

class RecordOracleTests(unittest.TestCase):
    def test_exact_oracle_domains(self):
        rows=r.cases()
        self.assertEqual(len(rows),1044)
        self.assertEqual(len({(x.name,x.args) for x in rows}),len(rows))
        self.assertEqual(r.oracle('ordered',(r.MIN,-1)),'overflow')
        self.assertEqual(r.oracle('ordered',(1,-1)),'invalid_shift')
        self.assertEqual(r.oracle('ordered',(1,0)),'division_by_zero')
        self.assertEqual(r.oracle('unused',(0,0)),'division_by_zero')
        self.assertIs(r.oracle('lazyfield',(False,1,0)),False)
        self.assertEqual(r.oracle('lazyfield',(True,1,0)),'division_by_zero')
    def test_mutation_observable(self):
        rows=r.cases()
        self.assertTrue(any(not r.same(x.result,r.oracle(x.name,x.args,True)) for x in rows))
        self.assertNotEqual(r.mutant(r.NESTED),r.NESTED)
        self.assertNotEqual(r.mutant(r.MONOMORPH,True),r.MONOMORPH)
    def test_resource_bound_generation(self):
        self.assertEqual(r.record_bound(32).count('struct R'),32)
        self.assertEqual(r.record_bound(33).count('struct R'),33)
        self.assertEqual(r.field_bound(8).count('int f'),8)
        self.assertEqual(r.field_bound(9).count('int f'),9)

class COracleTests(unittest.TestCase):
    def test_portable_shift(self):
        for op in ('<<','>>'):
            with self.assertRaises(c.a.Trap):c.calc(op,-1,0)
        self.assertEqual(c.calc('>>',r.MAX,63),0)
        self.assertEqual(c.calc('<<',0,63),0)
        with self.assertRaises(c.a.Trap):c.calc('<<',1,63)
        with self.assertRaises(c.a.Trap):c.calc('>>',1,64)
    def test_checked_division_and_remainder(self):
        self.assertEqual(c.calc('/',-7,3),-2)
        self.assertEqual(c.calc('%',-7,3),-1)
        for op in ('/','%'):
            with self.assertRaises(c.a.Trap):c.calc(op,r.MIN,-1)
            with self.assertRaises(c.a.Trap):c.calc(op,1,0)
    def test_corpus_and_mutation(self):
        good,bad=c.corpus()
        self.assertTrue(all(x.x>=0 for x in good if x.op in ('<<','>>')))
        self.assertTrue(any(x.result!=x.mutant_result for x in good))
        self.assertTrue(any(k=='negative C shift operand' for _,_,_,k in bad))
        self.assertNotEqual(c.source(good),c.source(good,True))

if __name__=='__main__':unittest.main()
