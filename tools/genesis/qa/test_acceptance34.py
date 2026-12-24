import subprocess
import unittest
from unittest.mock import patch
import acceptance34 as l
import acceptance34_rust as r
class NegativeDiagnosticTests(unittest.TestCase):
    def test_only_clean_compiler_diagnostic_counts(self):
        for rc, stdout, stderr, valid in (
            (1, b'', b'DUR Genesis: invalid type\n', True),
            (101, b'', b'thread panicked', False),
            (-11, b'', b'DUR Genesis: partial diagnostic', False),
            (1, b'', b'launcher error', False),
            (1, b'partial output', b'DUR Genesis: invalid type', False),
            (0, b'', b'DUR Genesis: invalid type', False),
        ):
            with self.subTest(rc=rc, stdout=stdout, stderr=stderr), patch.object(l.subprocess, 'run', return_value=subprocess.CompletedProcess([], rc, stdout, stderr)):
                if valid:
                    self.assertEqual(l.checked_invoke([], '.', reject=True), stderr)
                else:
                    with self.assertRaises(AssertionError):
                        l.checked_invoke([], '.', reject=True)

class RangeOracleTests(unittest.TestCase):
    def test_domain_and_negative_control(self):
        rows=l.cases();self.assertEqual(len(rows),113)
        self.assertEqual(len({(x.name,x.args) for x in rows}),len(rows))
        self.assertEqual(sum(not l.a.same(x.result,l.oracle(x.name,x.args,True)) for x in rows),8)
        self.assertEqual(l.oracle('add',(30,)),42);self.assertEqual(l.oracle('add',(30,),True),18)
    def test_edges_and_early_trap(self):
        self.assertEqual(l.oracle('empty',(42,)),42);self.assertEqual(l.oracle('decreasing',(42,)),42)
        self.assertEqual(l.oracle('maxcount',(0,)),32);self.assertEqual(l.oracle('maxcount',(l.MAX,)),'overflow')
        self.assertEqual(l.oracle('late',(0,1)),'division_by_zero')
        self.assertEqual(l.oracle('minedge',(0,)),l.MIN);self.assertEqual(l.oracle('maxedge',(0,)),l.MAX-1)
class RustMutationOracleTests(unittest.TestCase):
    def test_checked_corpus(self):
        good,bad=r.corpus();self.assertEqual(len(good),666);self.assertEqual(len(bad),180)
        self.assertTrue(any(x.result!=x.mutant_result for x in good));self.assertTrue(any(op=='div' and x==r.a.MIN and y==-1 for x,y,op,_ in bad))
    def test_signed_checked_and_bitwise(self):
        self.assertEqual(r.calc('div',-7,3),-2);self.assertEqual(r.calc('rem',-7,3),-1)
        self.assertEqual(r.calc('shr',r.a.MIN,63),-1);self.assertEqual(r.calc('xor',-1,1),-2)
        with self.assertRaises(r.a.Trap):r.calc('shl',1,63)
        with self.assertRaises(r.a.Trap):r.calc('rem',r.a.MIN,-1)
if __name__=='__main__':unittest.main()
