import unittest
import acceptance22 as a


class SourceImportOracle(unittest.TestCase):
    def test_exact_bool_integer_distinction(self):
        self.assertFalse(a.same(True,1))
        self.assertFalse(a.same(False,0))
        self.assertTrue(a.same(False,False))
        self.assertTrue(a.same(42,42))
        self.assertIs(a.value({'profile':'genesis-typed-vm-v1','outcome':'returned','value':{'bool':False}}),False)
        self.assertEqual(a.value({'profile':'genesis-typed-vm-v1','outcome':'returned','value':{'int':'42'}}),42)
        for cell in ({'bool':1},{'int':1},{'int':'01'},{'int':str(a.MAX+1)}):
            with self.assertRaises(ValueError):
                a.value({'profile':'genesis-typed-vm-v1','outcome':'returned','value':cell})

    def test_known_sizes_and_mutation_index_counts(self):
        for dialect,n,m in [('c-bool',53,13),('c-native',53,10),('rust',379,13)]:
            rows=a.cases(dialect)
            self.assertEqual(len(rows),n)
            self.assertEqual(len({(fn,args) for fn,args,_ in rows}),n)
            self.assertEqual(sum(not a.same(v,a.oracle(fn,args,dialect,True)) for fn,args,v in rows),m)

    def test_native_driver_renames_only_original_entry(self):
        for d,src in [('c-bool',a.C_BOOL),('c-native',a.C_NATIVE),('rust',a.RUST)]:
            old='fn main()->i64' if d=='rust' else 'int main(void)'
            new='fn foreign_entry()->i64' if d=='rust' else 'int foreign_entry(void)'
            self.assertTrue(a.native_source(src,d,a.cases(d)).startswith(src.replace(old,new,1)))
            self.assertNotEqual(a.mutated(src,d),src)

    def test_independent_truth_and_signed_boundaries(self):
        self.assertIs(a.oracle('nested',(True,False,True,False),'rust'),False)
        self.assertIs(a.oracle('comb',(True,False,True),'c-bool'),False)
        self.assertIs(a.oracle('comb',(True,False,True),'c-bool',True),True)
        self.assertEqual(a.oracle('signed',(True,),'rust'),a.MIN)
        self.assertEqual(a.oracle('signed',(False,),'rust'),a.MAX)


if __name__=='__main__':unittest.main()
