import unittest
import acceptance29 as a
import acceptance29_locals as l

class NestedAndKnownLocalOracle(unittest.TestCase):
    def test_nested_eager_and_projection(self):
        self.assertEqual(a.oracle('unused',(1,0)),'division_by_zero')
        self.assertEqual(a.oracle('ordered',(a.MIN,-1)),'overflow')
        self.assertEqual(a.oracle('ordered',(1,-1)),'invalid_shift')
        self.assertIs(a.oracle('lazyfield',(False,1,0)),False)
        self.assertEqual(a.oracle('depththree',(42,17,True,True)),42)
        self.assertEqual(a.oracle('depththree',(42,17,True,False)),17)

    def test_nested_fixed_corpus_mutant_and_bound(self):
        rows=a.cases();subset=a.representative(rows)
        self.assertEqual(len(rows),1044)
        self.assertEqual(len({(r.name,r.args) for r in rows}),1044)
        self.assertEqual(sum(not a.same(r.result,a.oracle(r.name,r.args,True)) for r in rows),169)
        self.assertEqual(len(subset),47)
        self.assertEqual(sum(not a.same(r.result,a.oracle(r.name,r.args,True)) for r in subset),5)
        self.assertEqual(a.leaf_bound(32).count('int'),33) # 32 field types, 1 return type
        self.assertEqual(a.leaf_bound(33).count('int'),34)

    def test_known_local_math_and_refusal_model(self):
        self.assertEqual(l.calc('/',-7,3),-2)
        self.assertEqual(l.calc('%',-7,3),-1)
        self.assertEqual(l.calc('>>',-7,1),-4)
        self.assertEqual(l.calc('<<',-1,63),a.MIN)
        for op,x,y,kind in [('+',a.MAX,1,'overflow'),('%',a.MIN,-1,'overflow'),('>>',1,64,'invalid_shift')]:
            with self.assertRaisesRegex(a.Trap,kind):l.calc(op,x,y)

    def test_local_fixed_corpus_and_mutant(self):
        rows,bad=l.corpus();subset=l.representative(rows)
        self.assertEqual(len(rows),423);self.assertEqual(len(bad),180)
        self.assertEqual(sum(r.result!=r.mutant_result for r in rows),116)
        self.assertEqual(len(subset),25);self.assertEqual(sum(r.result!=r.mutant_result for r in subset),6)
        for lang in ('go','rust'):
            text=l.source(rows[:1],lang)
            self.assertIn('int64' if lang=='go' else 'i64',text)

if __name__=='__main__':unittest.main()
