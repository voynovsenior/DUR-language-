import unittest
import acceptance36 as q
class EnumOracle(unittest.TestCase):
    def test_return_and_first_fault(self):
        self.assertEqual(q.oracle('Alpha',41),42)
        self.assertEqual(q.oracle('Alpha',41,True),40)
        self.assertEqual(q.oracle('Alpha',q.a.MAX),'overflow')
        self.assertEqual(q.oracle('Beta',q.a.MAX),'division_by_zero')
        self.assertEqual(q.oracle('Gamma',q.a.MIN),'overflow')
    def test_constructor_orders(self):
        all_layouts=list(q.itertools.permutations(q.NAMES))
        self.assertEqual(len(all_layouts),6)
        for layout in all_layouts:
            for wild in (False,True):
                text=q.program(layout,layout,wild)
                self.assertIn('enum E{'+','.join(layout)+'}',text)
                self.assertEqual(text.count('_=>'),4 if wild else 0)
if __name__=='__main__':unittest.main()
