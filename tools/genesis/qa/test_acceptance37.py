import unittest
import acceptance37 as q
class PayloadOracle(unittest.TestCase):
    def test_selected_payload_and_mutant(self):
        self.assertEqual(q.oracle('full',(0,1,True)),(11,['first','second','fourth','chosen']))
        self.assertEqual(q.oracle('partial',(4,1,False)),(5,['first','second','fourth']))
        self.assertEqual(q.oracle('wild',(4,1,True)),(42,['first','second','fourth']))
        self.assertNotEqual(q.oracle('full',(0,2,True)),q.oracle('full',(0,2,True),True))
    def test_discarded_payload_fault_order(self):
        self.assertEqual(q.oracle('wild',(q.a.MAX,0,False)),('overflow',['first']))
        self.assertEqual(q.oracle('wild',(q.a.MIN,0,False)),('division_by_zero',['first','second']))
        self.assertEqual(q.oracle('partial',(q.a.MIN,1,True)),('overflow',['first','second','fourth']))
if __name__=='__main__':unittest.main()
