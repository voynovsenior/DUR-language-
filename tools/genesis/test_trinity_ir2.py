import unittest
import trinity_ir2 as t


class CallsTests(unittest.TestCase):
    def test_order_and_binding(self):
        for name, args, expected in [
            ('fixedsquare',[],49), ('first',[7],50), ('ordercall',[4,1],3),
            ('repeatlocal',[t.MIN],0), ('deepcall',[2,-3],-1),
            ('nested',[3,-1],8), ('twocalls',[2,3],13),
            ('ignorearg',[t.MAX,1],1),
        ]:
            with self.subTest(name=name,args=args):
                self.assertEqual(t.invoke(name,args),expected)

    def test_eager_unused_argument_and_binding_trap(self):
        for name, args in [('ignoredlocal',[t.MAX]), ('argtrap',[t.MAX,0]),
                           ('bindtrap',[t.MIN]), ('repeatlocal',[t.MAX]),
                           ('nested',[0,t.MIN]), ('first',[3037000500]),
                           ('twocalls',[3037000499,3037000499])]:
            with self.subTest(name=name,args=args), self.assertRaises(OverflowError):
                t.invoke(name,args)

    def test_fixture_order_and_negative_control(self):
        self.assertIn('difference(x, y)', t.source())
        self.assertIn('otherdifference(y, x)', t.source(True))
        self.assertIn('return (y - x)', t.source(True))
        r=t.fixtures()
        self.assertEqual(len(r),len(set((name,args) for name,args,_ in r)))


if __name__ == '__main__':
    unittest.main()
