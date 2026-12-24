import unittest
import trinity_short_circuit as s

class ShortCircuitTests(unittest.TestCase):
    def test_skip_and_eager_traps(self):
        for name,args,result in [
            ('orgate',(0,0),{'value':'17'}),('andgate',(0,0),{'value':'13'}),
            ('notgate',(0,0),{'value':'29'}),('firsttrap',(s.t.MAX,0),{'trap':'i64_overflow'}),
            ('andtrap',(-2,0),{'value':'43'}),('andtrap',(1,0),{'trap':'division_by_zero'}),
            ('shiftgate',(s.t.MAX,-1),{'value':'47'}),('shiftgate',(1,64),{'trap':'invalid_shift'}),
            ('localgate',(s.t.MAX,0),{'trap':'i64_overflow'}),
        ]:
            with self.subTest(name=name,args=args):self.assertEqual(s.expected(name,args)[0],result)

    def test_exact_fuel_and_order(self):
        for name,args,result,cost in [
            ('probeor',(0,0),{'value':'7'},6),('probeor',(1,1),{'value':'7'},12),
            ('probeor',(1,0),{'trap':'division_by_zero'},7),
            ('probeand',(0,0),{'value':'9'},6),('probeand',(1,1),{'value':'7'},12),
            ('probeand',(1,0),{'trap':'division_by_zero'},7),
            ('probenot',(0,0),{'value':'9'},6),('probenot',(1,1),{'value':'9'},12),
            ('probenot',(1,0),{'trap':'division_by_zero'},7),
        ]:
            with self.subTest(name=name,args=args):
                self.assertEqual(s.expected(name,args)[:2],(result,cost))
                self.assertEqual(s.expected(name,args,fuel=cost-1)[:2],({'trap':'fuel_exhausted'},cost-1))

    def test_mutant_and_corpus(self):
        rows=s.cases()
        self.assertEqual(len(rows),1694)
        self.assertEqual(len({(n,a) for n,a,_ in rows}),1694)
        self.assertEqual(s.expected('orgate',(0,0),True)[0],{'trap':'division_by_zero'})
        self.assertEqual(s.expected('callorgate',(0,0),True)[0],{'trap':'division_by_zero'})
        self.assertNotEqual(s.source(),s.source(True))

if __name__=='__main__':unittest.main()
