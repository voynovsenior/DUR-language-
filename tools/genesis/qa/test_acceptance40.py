import unittest
import acceptance40 as q
class PythonJoinOracle(unittest.TestCase):
    def test_intersection_and_dynamic(self):
        self.assertEqual(q.oracle(q.a.Case('known',(True,),0)),42)
        self.assertEqual(q.oracle(q.a.Case('known',(False,),0)),42)
        self.assertEqual(q.oracle(q.a.Case('reset',(True,-1),0)),42^-1)
        self.assertEqual(q.oracle(q.a.Case('reset',(False,-1),0)),42^7)
        self.assertIs(q.oracle(q.a.Case('flip',(False,True),False)),True)
    def test_mutant_and_three_joins(self):
        for a,b,c in q.itertools.product((False,True),repeat=3):
            v=q.a.Case('choose',(a,b,c,8),0)
            self.assertIs(type(q.oracle3(v)),int)
        self.assertNotEqual(q.oracle3(q.a.Case('choose',(True,False,False,8),0)),q.oracle3(q.a.Case('choose',(True,False,False,8),0),True))
if __name__=='__main__':unittest.main()
