import unittest
import acceptance38 as q
class DynamicPayloadOracle(unittest.TestCase):
    def test_selected_branch_and_overwrite(self):
        self.assertEqual(q.oracle('full',(True,0,1,1)),(2^10,['initial1','initial2','condition','yes1','yes2','chosen']))
        self.assertEqual(q.oracle('full',(False,0,1,1)),(0^-1,['initial1','initial2','condition','no1','no2','chosen']))
        self.assertEqual(q.oracle('nullary',(True,0,1,0)),(42,['initial1','initial2','condition']))
        self.assertEqual(q.oracle('wild',(True,0,1,1)),(42,['initial1','initial2','condition','yes1','yes2']))
    def test_first_fault_and_branch_only(self):
        self.assertEqual(q.oracle('wild',(False,q.a.MAX,0,q.a.MIN)),('overflow',['initial1']))
        self.assertEqual(q.oracle('wild',(True,0,0,q.a.MAX)),('division_by_zero',['initial1','initial2']))
        self.assertEqual(q.oracle('full',(True,0,1,0)),('division_by_zero',['initial1','initial2','condition','yes1','yes2']))
        self.assertEqual(q.oracle('full',(False,0,1,0)),(0,['initial1','initial2','condition','no1','no2','chosen']))
if __name__=='__main__':unittest.main()
