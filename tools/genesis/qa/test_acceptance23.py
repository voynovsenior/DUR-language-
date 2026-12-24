import unittest
import acceptance23 as a

class LazyReturnOracle(unittest.TestCase):
    def test_exact_type_and_truth_grid(self):
        self.assertFalse(a.same(True,1))
        for x in a.BOOL:
            for y in a.BOOL:
                self.assertIs(a.oracle('both',(x,y))[0],x and y)
                self.assertIs(a.oracle('either',(x,y))[0],x or y)
                self.assertIs(a.oracle('xorish',(x,y))[0],x!=y)

    def test_skipped_and_reached_checks(self):
        r,e,fn=a.oracle('callgate',(False,1,0));self.assertIs(r,False);self.assertIsNone(fn)
        self.assertEqual(e,[('callgate','Arg(0)'),('callgate','BranchFalse'),('callgate','Bool(false)'),('callgate','Ret')])
        r,e,fn=a.oracle('callgate',(True,1,0));self.assertEqual((r,len(e),fn),('division_by_zero',8,'callee'))
        self.assertEqual(e[-1],('callee','Div'))
        self.assertEqual(a.oracle('firsttrap',(False,a.MIN,-1))[0],'overflow')
        self.assertEqual(a.oracle('firsttrap',(False,1,-1))[0],'invalid_shift')
        self.assertIs(a.oracle('firsttrap',(True,1,0))[0],True)

    def test_fuel_and_nested_not(self):
        for x in a.BOOL:
            for y in a.BOOL:
                self.assertEqual(len(a.oracle('both',(x,y))[1]),6 if x else 4)
                self.assertEqual(len(a.oracle('either',(x,y))[1]),4 if x else 6)
        r,e,fn=a.oracle('combo',(False,True,True,True));self.assertIs(r,True)
        self.assertEqual(e,[('combo','Arg(0)'),('combo','BranchFalse'),('combo','Bool(true)'),('combo','Ret')])

    def test_fixed_corpus_and_mutant(self):
        rows=a.cases();self.assertEqual(len(rows),1118)
        self.assertEqual(len({(r.name,r.args) for r in rows}),1118)
        self.assertEqual(sum(not a.same(r.result,a.oracle(r.name,r.args,True)[0]) for r in rows),4)
        self.assertEqual(sum(r.name in a.FOREIGN_NAMES for r in rows),47)

if __name__=='__main__':unittest.main()
