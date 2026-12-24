import unittest
import trinity_vm as t

class VMWireTests(unittest.TestCase):
    def test_return_and_trap_wire(self):
        for value in ('0','-9223372036854775808','9223372036854775807'):
            self.assertEqual(t.normalize({'outcome':'returned','value':value}),{'value':value})
        for kind,norm in [('overflow','i64_overflow'),('fuel_exhausted','fuel_exhausted')]:
            self.assertEqual(t.normalize({'outcome':'trapped','trap':{'kind':kind}}),{'trap':norm})
    def test_bad_wire_never_passes(self):
        for value in (True,0,'-0','01','+1','9223372036854775808','-9223372036854775809','hi'):
            with self.subTest(value=value),self.assertRaises(ValueError):
                t.normalize({'outcome':'returned','value':value})
        with self.assertRaises(ValueError): t.normalize({'outcome':'trapped','trap':{'kind':'other'}})

if __name__=='__main__': unittest.main()
