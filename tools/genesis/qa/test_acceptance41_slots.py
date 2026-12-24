import unittest
import acceptance41_slots as q
class SlotOracle(unittest.TestCase):
    def test_suspended_residual(self):
        wire=b'DURIR 8 i64-bool-checked\nfn child 0 0 i64 a:i64\narg 0\nconst 1\nadd\nret\nend\nfn main 0 0 i64\nconst 9\nconst 2\ncall 0\nadd\nret\nend\n'
        f=q.parse(wire);self.assertEqual(q.static_path_peak(f,'child'),3);self.assertEqual(q.static_path_peak(f,'main'),4)
        trace=[{'depth':1,'function':'main','op':'Call(0)','phase':'before','stack':[9,2],'locals':[]},{'depth':2,'function':'child','op':'Add','phase':'before','stack':[2,1],'locals':[]}]
        self.assertEqual(q.trace_peak(f,trace),4)
    def test_branch_max(self):
        wire=b'DURIR 8 i64-bool-checked\nfn f 0 0 i64 b:bool\narg 0\nbrfalse 4\nconst 1\nret\nconst 2\nconst 3\nadd\nret\nend\n'
        self.assertEqual(q.static_path_peak(q.parse(wire),'f'),3)
if __name__=='__main__':unittest.main()
