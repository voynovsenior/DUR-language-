import unittest
import trinity_recovery as r

class RecoveryTests(unittest.TestCase):
    def test_ir_range_only(self):
        a=b'DURIR 2 i64-checked\nfn foo 1 4 a b\narg 0\narg 1\nsub\nend\n'
        b=a.replace(b'1 4 a',b'17 24 a')
        self.assertEqual(r.structural_ir(a),r.structural_ir(b))
        self.assertNotEqual(r.structural_ir(a),r.structural_ir(b.replace(b'sub',b'add')))
        self.assertNotEqual(r.structural_ir(a),r.structural_ir(b.replace(b'foo',b'bar')))
        self.assertNotEqual(r.structural_ir(a),r.structural_ir(b.replace(b' a b',b' b a')))
        self.assertNotEqual(r.structural_ir(a),r.structural_ir(b.replace(b'DURIR 2',b'DURIR 1')))
        with self.assertRaises(ValueError): r.structural_ir(a.replace(b'1 4 a',b'x 4 a'))

    def test_typed_traps(self):
        text = r.python_runner([('foo',(-2,),{'trap':'i64_overflow'})])
        self.assertIn('target.dur_fn_foo(-2)',text)
        self.assertIn('except target.DurOverflow:',text)
        self.assertNotIn('except OverflowError',text)
        self.assertIn('type(value) is int',text)

if __name__=='__main__': unittest.main()
