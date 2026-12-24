import unittest
import acceptance33 as a
import acceptance33_chain as c
class JoinOracleTests(unittest.TestCase):
    def test_domain_and_mutation(self):
        rows=a.cases();self.assertEqual(len(rows),592)
        self.assertEqual(len({(r.name,r.args) for r in rows}),len(rows))
        self.assertEqual(sum(not a.same(r.result,a.oracle(r.name,r.args,True)) for r in rows),85)
        self.assertNotEqual(a.mutant(a.NESTED),a.NESTED);self.assertNotEqual(a.mutant(a.MONOMORPH,True),a.MONOMORPH)
    def test_selected_branch_and_continuation(self):
        self.assertEqual(a.oracle('pick',(True,20,22)),42);self.assertEqual(a.oracle('pick',(False,20,22)),-2)
        self.assertEqual(a.oracle('pick',(True,20,22),True),-2);self.assertEqual(a.oracle('arithcond',(1,0)),'division_by_zero')
        self.assertEqual(a.oracle('skipped',(True,20,0)),42);self.assertEqual(a.oracle('skipped',(False,20,0)),'division_by_zero')
        self.assertEqual(a.oracle('once',(True,a.MAX)),'overflow');self.assertEqual(a.oracle('empty',(False,a.MAX)),a.MAX)
        self.assertEqual(a.oracle('late',(False,1,64)),'invalid_shift')
    def test_bounds(self):
        self.assertEqual(a.capture_bound(16).count('int p'),15);self.assertEqual(a.arm_bound(32).count('x+=1;'),32);self.assertEqual(a.join_bound(8).count('if(true)'),8)
class ChainOracleTests(unittest.TestCase):
    def test_framing_and_domains(self):
        contract=b'\x11'*32;s=c.state0(contract,-7)
        self.assertEqual(len(s),84);self.assertEqual(s[:36],b'DCS1'+contract)
        b=c.batch(s,100,[2,-1]);self.assertEqual(len(b),64);self.assertEqual(b[:36],b'DCT1'+c.digest(s))
        n=c.state_next(contract,s,b,2,-6,8);self.assertEqual(len(n),84);self.assertNotEqual(s[-32:],n[-32:])
    def test_checked_fold_and_gas(self):
        self.assertEqual(c.fold(20,[0,2,0],'branch'),(22,20));self.assertEqual(c.fold(22,[-2]+[0]*62+[22],'branch'),(42,388))
        with self.assertRaises(c.a.Trap):c.fold(100,[2,0],'divide')
        with self.assertRaises(c.a.Trap):c.fold(a.MAX-1,[1,1],'add')
if __name__=='__main__':unittest.main()
