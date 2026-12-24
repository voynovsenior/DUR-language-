import unittest
import trinity_ir4 as t


class NestedTests(unittest.TestCase):
    def test_lazy_branches(self):
        for name,x,y,result in [('fork',-1,t.t.MAX,11),('fork',0,1,-1),
                                ('guard',1,t.t.MIN,72),('outercall',0,1,91),
                                ('outercall',1,t.t.MIN,72),('guard',0,-1,81)]:
            with self.subTest(name=name,x=x,y=y):
                self.assertEqual(t.reference(name,x,y),result)

    def test_selected_overflow(self):
        for fn,x,y in [('fork',-1,t.t.MIN),('fork',t.t.MAX,t.t.MAX),
                       ('guard',0,t.t.MIN),('guard',0,-3037000500),('outercall',0,t.t.MIN)]:
            with self.subTest(fn=fn,x=x,y=y), self.assertRaises(OverflowError):
                t.reference(fn,x,y)

    def test_control_and_vectors(self):
        rows = t.cases()
        self.assertEqual(len(rows),261)
        self.assertEqual(len({(f,a) for f,a,_ in rows}),len(rows))
        for lang in ('dur','c','rust'):
            src, bad = t.source(lang), t.source(lang,True)
            self.assertEqual(src.replace('y <= x','y > x',1),bad)
            self.assertNotEqual(src,bad)
        self.assertEqual(sum(f=='fork' and a[0]<0 for f,a,_ in rows),36)


if __name__ == '__main__':
    unittest.main()
