import unittest
import acceptance31 as a
import acceptance31_python as py

class ArrayOracleTests(unittest.TestCase):
    def test_domain_and_checked_trap(self):
        rows=a.cases()
        self.assertEqual(len(rows),1044)
        self.assertEqual(len({(r.name,r.args) for r in rows}),len(rows))
        self.assertEqual(a.oracle('ordered',(a.MIN,-1)),'overflow')
        self.assertEqual(a.oracle('ordered',(1,-1)),'invalid_shift')
        self.assertEqual(a.oracle('ordered',(1,0)),'division_by_zero')
        self.assertEqual(a.oracle('unused',(0,0)),'division_by_zero')
        self.assertIs(a.oracle('lazyfield',(False,1,0)),False)
        self.assertEqual(a.oracle('lazyfield',(True,1,0)),'division_by_zero')
    def test_mutation_observable(self):
        changed=[r for r in a.cases() if not a.same(r.result,a.oracle(r.name,r.args,True))]
        self.assertEqual(len(changed),169)
        self.assertNotEqual(a.mutant(a.NESTED),a.NESTED)
        self.assertNotEqual(a.mutant(a.MONOMORPH,True),a.MONOMORPH)
    def test_bound(self):
        self.assertIn('int[64]',a.array_bound(64))
        self.assertIn('a[63]',a.array_bound(64))
        self.assertIn('bool[65]',a.array_bound(65,'bool'))
        self.assertIn('a[64]',a.array_bound(65,'bool'))

class PythonWitnessOracleTests(unittest.TestCase):
    def test_floor_div_and_rem_exact_domain(self):
        for op in ('/','%'):
            for x,y in [(-7,3),(7,-3)]:
                with self.assertRaises(py.a.Trap):py.calc(op,x,y)
            with self.assertRaises(py.a.Trap):py.calc(op,a.MIN,-1)
            with self.assertRaises(py.a.Trap):py.calc(op,1,0)
        self.assertEqual(py.calc('/',-7,-3),2)
        self.assertEqual(py.calc('%',-7,-3),-1)
        self.assertEqual(py.calc('/',-8,4),-2)
        self.assertEqual(py.calc('%',-8,4),0)
    def test_signed_shift_and_mutation(self):
        self.assertEqual(py.calc('<<',-1,63),a.MIN)
        self.assertEqual(py.calc('>>',a.MIN,63),-1)
        with self.assertRaises(py.a.Trap):py.calc('<<',1,63)
        good,bad=py.corpus()
        self.assertEqual(len(good),387)
        self.assertEqual(len(bad),216)
        self.assertTrue(any(x.result!=x.mutant_result for x in good))
        self.assertTrue(any(k=='floor/trunc semantic mismatch' for _,_,_,k in bad))
        self.assertNotEqual(py.source(good),py.source(good,True))

if __name__=='__main__':unittest.main()
