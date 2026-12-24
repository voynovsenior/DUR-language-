import unittest
import trinity_bool_literals as s

class BoolLiteralTests(unittest.TestCase):
    def test_literal_and_lazy_exact_cost(self):
        for name,args,want,cost in [
            ('puretrue',(0,0),{'value':'3'},6),('purefalse',(0,0),{'value':'9'},6),
            ('skipor',(1,0),{'value':'11'},6),('skipand',(1,0),{'value':'19'},6),
            ('takeor',(1,0),{'trap':'division_by_zero'},7),
            ('takeand',(1,1),{'value':'31'},12),
            ('notgate',(s.t.MAX,0),{'trap':'i64_overflow'},7),
            ('shiftguard',(1,64),{'value':'67'},10),
        ]:
            with self.subTest(name=name,args=args):
                self.assertEqual(s.expected(name,args)[:2],(want,cost))
                self.assertEqual(s.expected(name,args,fuel=cost-1)[:2],({'trap':'fuel_exhausted'},cost-1))

    def test_mutant_changes_truth_and_trap(self):
        self.assertEqual(s.expected('literalswitch',(1,0))[0],{'trap':'division_by_zero'})
        self.assertEqual(s.expected('literalswitch',(1,0),True)[0],{'value':'83'})
        self.assertEqual(s.expected('callliteral',(1,-1))[0],{'value':'-90'})
        self.assertEqual(s.expected('callliteral',(1,-1),True)[0],{'value':'-84'})
        self.assertNotEqual(s.source(),s.source(True))

    def test_semantic_corpus_and_no_bool_arithmetic(self):
        rows=s.cases()
        self.assertEqual(len(rows),1694)
        self.assertEqual(len({(n,a) for n,a,_ in rows}),1694)
        with self.assertRaises(ValueError):s.Oracle().arithmetic(True,{})
        self.assertEqual(s.expr(True),'true')
        self.assertEqual(s.expr(False),'false')

if __name__=='__main__':unittest.main()
