import unittest
import acceptance28 as a

class StaticTupleOracle(unittest.TestCase):
    def test_signed_math(self):
        self.assertEqual(a.operation('/',-7,3),-2)
        self.assertEqual(a.operation('%',-7,3),-1)
        self.assertEqual(a.operation('>>',-7,1),-4)
        self.assertEqual(a.operation('<<',-1,63),a.MIN)
        for op,x,y,kind in [('/',1,0,'division_by_zero'),('%',a.MIN,-1,'overflow'),('<<',1,63,'overflow'),('>>',1,64,'invalid_shift')]:
            with self.assertRaisesRegex(a.ArithmeticTrap,kind):a.operation(op,x,y)

    def test_fixed_static_and_mutation(self):
        good,bad=a.static_corpus();self.assertEqual((len(good),len(bad)),(428,160))
        self.assertEqual(sum(r.result!=r.mutant_result for r in good),154)
        self.assertEqual(len({r.name for r in good}),428)
        self.assertTrue(all(a.MIN<=r.result<=a.MAX and a.MIN<=r.mutant_result<=a.MAX for r in good))
        self.assertTrue(all(len(x)<=100 for x in a.chunks(good)))

    def test_tuple_eager_and_lazy(self):
        self.assertEqual(a.tuple_oracle('unused',(1,0)),'division_by_zero')
        self.assertEqual(a.tuple_oracle('ordered',(a.MIN,-1)),'overflow')
        self.assertEqual(a.tuple_oracle('ordered',(1,-1)),'invalid_shift')
        self.assertIs(a.tuple_oracle('lazyfield',(False,1,0)),False)
        self.assertEqual(a.tuple_oracle('lazyfield',(True,1,0)),'division_by_zero')
        self.assertEqual(a.tuple_oracle('takefirst',(42,17)),42)
        self.assertEqual(a.tuple_oracle('takefirst',(42,17),True),17)

    def test_fixed_tuple_and_representatives(self):
        rows=a.tuple_cases();subset=a.tuple_representative(rows)
        self.assertEqual(len(rows),848);self.assertEqual(len(subset),47)
        self.assertEqual(sum(not a.same(r.result,a.tuple_oracle(r.name,r.args,True)) for r in rows),85)
        self.assertEqual(sum(not a.same(r.result,a.tuple_oracle(r.name,r.args,True)) for r in subset),5)
        self.assertTrue({'overflow','division_by_zero','invalid_shift'}<={r.result for r in subset if type(r.result) is str})

if __name__=='__main__':unittest.main()
