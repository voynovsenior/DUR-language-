import unittest
import trinity_ir8 as t


class TypedOracleTest(unittest.TestCase):
    def test_exact_value_kind(self):
        self.assertFalse(t.same_value(True,1))
        self.assertFalse(t.same_value(False,0))
        self.assertTrue(t.same_value(False,False))
        self.assertTrue(t.same_value(1,1))

    def test_signed_math(self):
        for a,b,q,r in [(-7,3,-2,-1),(7,-3,-2,1),(-7,-3,2,-1),(t.MIN,1,t.MIN,0)]:
            self.assertEqual((t.div(a,b),t.rem(a,b)),(q,r))
        self.assertEqual(t.shr(-7,1),-4)
        self.assertEqual(t.shl(-1,63),t.MIN)
        for fn,args,kind in [(t.div,(t.MIN,-1),'overflow'),(t.rem,(t.MIN,-1),'overflow'),
                             (t.div,(1,0),'division_by_zero'),(t.shl,(1,63),'overflow'),
                             (t.shr,(0,-1),'invalid_shift')]:
            with self.assertRaisesRegex(t.ArithmeticTrap,kind): fn(*args)

    def test_independent_laziness_order_eager_call(self):
        self.assertIs(t.expected('lazyand',(1,0,False)),False)
        self.assertIs(t.expected('lazyor',(1,0,True)),True)
        self.assertEqual(t.expected('lazyand',(1,0,True)),'division_by_zero')
        self.assertEqual(t.expected('lazyor',(1,0,False)),'division_by_zero')
        self.assertEqual(t.expected('firsttrap',(t.MIN,-1)),'overflow')
        self.assertEqual(t.expected('firsttrap',(1,-1)),'invalid_shift')
        self.assertEqual(t.expected('eagercall',(1,0)),'division_by_zero')

    def test_fixed_corpus_and_mutation(self):
        rows=t.cases()
        self.assertEqual(len(rows),1584)
        self.assertEqual(len({(r.name,r.args) for r in rows}),len(rows))
        self.assertEqual(sum(not t.same_value(r.result,t.mutant_expected(r)) for r in rows),245)
        self.assertEqual(t.mutant_source().count('return !x;'),0)

    def test_exact_harness_suffix_and_unmodified_bodies(self):
        for target,suffix in t.WRAPPERS.items():
            prefix='untouched export body\n'
            out=t.append_harness(prefix+suffix,target,t.cases()[:2])
            self.assertTrue(out.startswith(prefix))
            self.assertIn('dur_fn_flip',out)
            with self.assertRaises(ValueError):
                t.append_harness(prefix,target,t.cases()[:2])
        self.assertEqual(t.arg_literal(t.MIN,'c'),'INT64_MIN')
        self.assertEqual(t.arg_literal(t.MIN,'rust'),'i64::MIN')


if __name__ == '__main__': unittest.main()
