import unittest
import acceptance32 as a
import acceptance32_python as p

class LinearMutationOracleTests(unittest.TestCase):
    def test_domain_and_compound(self):
        rows=a.cases()
        self.assertEqual(len(rows),964)
        self.assertEqual(len({(r.name,r.args) for r in rows}),len(rows))
        self.assertEqual(a.compound('div',-7,3),-2)
        self.assertEqual(a.compound('rem',-7,3),-1)
        self.assertEqual(a.compound('shr',a.MIN,63),-1)
        with self.assertRaises(a.Trap):a.compound('shl',1,63)
        with self.assertRaises(a.Trap):a.compound('shr',1,64)
        with self.assertRaises(a.Trap):a.compound('rem',a.MIN,-1)
    def test_state_and_traps(self):
        self.assertEqual(a.oracle('overwrite',(a.MAX,1)),'overflow')
        self.assertEqual(a.oracle('settrap',(1,0)),'division_by_zero')
        self.assertEqual(a.oracle('rhsfirst',(a.MAX,0)),'division_by_zero')
        self.assertEqual(a.oracle('snapshot',(3,5)),6)
        self.assertEqual(a.oracle('cross',(3,5)),2)
        self.assertIs(a.oracle('boolset',(True,False)),True)
        self.assertIs(a.oracle('boollazy',(True,0)),False)
        self.assertEqual(a.oracle('boollazy',(False,0)),'division_by_zero')
    def test_mutation_observable(self):
        self.assertEqual(sum(not a.same(r.result,a.oracle(r.name,r.args,True)) for r in a.cases()),42)
        self.assertNotEqual(a.mutant(a.NESTED),a.NESTED)
        self.assertNotEqual(a.mutant(a.MONOMORPH,True),a.MONOMORPH)
class PythonTupleOracleTests(unittest.TestCase):
    def test_distinct_domain_and_mutation(self):
        rows=p.cases()
        self.assertEqual(len(rows),612)
        self.assertEqual(len({(r.name,r.args) for r in rows}),len(rows))
        self.assertEqual(sum(not p.a.same(r.result,p.oracle(r.name,r.args,True)) for r in rows),169)
        self.assertNotEqual(p.mutate(p.SOURCE),p.SOURCE)
    def test_projection_logic(self):
        self.assertEqual(p.oracle('first',(42,17,True)),42)
        self.assertEqual(p.oracle('first',(42,17,True),True),17)
        self.assertEqual(p.oracle('chain',(42,17,False)),42^17)
        self.assertEqual(p.oracle('deep',(42,17,True,False)),17)
        self.assertIs(p.oracle('logic',(False,False,True)),True)
        self.assertEqual(p.oracle('known',()),7)

if __name__=='__main__':unittest.main()
