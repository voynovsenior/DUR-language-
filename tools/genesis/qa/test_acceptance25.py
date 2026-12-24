import unittest
import acceptance25 as a

class MultiAndPythonOracle(unittest.TestCase):
    def test_exact_value_types(self):
        self.assertFalse(a.same(True,1))
        self.assertIs(a.value({'profile':'genesis-typed-vm-v1','outcome':'returned','value':{'bool':False}}),False)
        self.assertEqual(a.value({'profile':'genesis-typed-vm-v1','outcome':'returned','value':{'int':str(a.MIN)}}),a.MIN)

    def test_generic_grid_and_mutation(self):
        rows=a.generic_cases();self.assertEqual(len(rows),278)
        self.assertEqual(len({(r.name,r.args) for r in rows}),278)
        self.assertEqual(sum(not a.same(r.result,a.generic_oracle(r.name,r.args,True)) for r in rows),223)
        self.assertEqual(a.generic_oracle('picki',(True,a.MIN,a.MAX)),a.MIN)
        self.assertEqual(a.generic_oracle('picki',(True,a.MIN,a.MAX),True),a.MAX)
        self.assertEqual(a.generic_mutant(a.GENERIC).count('if(flag){return b;}else{return x;}'),1)

    def test_python_math_and_mutation(self):
        rows=a.py_cases();self.assertEqual(len(rows),2524)
        self.assertEqual(len({(r.name,r.args) for r in rows}),2524)
        self.assertEqual(sum(not a.same(r.result,a.py_oracle(r.name,r.args,True)) for r in rows),106)
        self.assertEqual(a.py_oracle('invert',(a.MIN,)),a.MAX)
        self.assertEqual(a.py_oracle('invert',(a.MAX,)),a.MIN)
        self.assertEqual(a.py_oracle('constants',()),-36)
        self.assertIs(a.py_oracle('gate',(a.MIN,1,False)),False)
        self.assertIs(a.py_oracle('gate',(a.MIN,1,True),True),True)

    def test_bound_fixture_sizes(self):
        self.assertEqual(a.bound_program(62).count('<T>'),62)
        self.assertEqual(a.bound_program(63).count('<T>'),63)
        self.assertEqual(a.MONOMORPH.count('__genesis_bool('),9)

if __name__=='__main__':unittest.main()
