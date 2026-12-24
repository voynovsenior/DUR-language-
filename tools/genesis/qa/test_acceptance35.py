import unittest
import acceptance35 as q
class Phase38Oracle(unittest.TestCase):
    def test_selected_sequential_branches(self):
        for v in (0,10,-10):
            for a,b,c in q.itertools.product((False,True),repeat=3):
                x=v+10 if a else v-2;y=x*2 if b else -x
                self.assertEqual(q.oracle('three',(v,a,b,c)),y+2 if c else y-4)
                self.assertEqual(q.oracle('three',(v,a,b,c),True),y-2 if c else y-4)
    def test_early_and_late_overflow(self):
        self.assertEqual(q.oracle('three',(q.a.MAX,True,False,True)),'overflow')
        self.assertEqual(q.oracle('three',(q.a.MAX-11,True,True,False)),'overflow')
        self.assertEqual(q.oracle('three',(10,True,True,True)),42)
    def test_go_bitclear(self):
        self.assertEqual(q.go_calc('andnot',-1,7),-8)
        self.assertEqual(q.go_calc('andnot',7,-1),0)
if __name__=='__main__':unittest.main()
