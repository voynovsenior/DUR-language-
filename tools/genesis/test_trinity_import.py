import unittest
import trinity_import as t

class SourceImportOracle(unittest.TestCase):
    def test_explicit_values_and_lazy(self):
        for name,args,value in [('square',[7],49),('callsquare',[7],50),
                                ('difference',[5,2],3),('signedcmp',[t.t.MIN,t.t.MAX],137),
                                ('lazy',[1,t.t.MIN],42),('repeatbind',[3],1),('aftercall',[3,10],9)]:
            with self.subTest(name=name): self.assertEqual(t.invoke(name,args),value)
    def test_overflow(self):
        for name,args in [('square',[3037000500]),('zeroafter',[t.t.MAX,1]),
                          ('lazy',[0,t.t.MIN]),('repeated',[t.t.MAX]),('eagercond',[t.t.MAX,0])]:
            with self.subTest(name=name),self.assertRaises(OverflowError): t.invoke(name,args)
    def test_independent_inputs(self):
        self.assertIn('return (x - y);',t.source('c'))
        self.assertIn('return (y - x);',t.source('c',True))
        self.assertIn('(y).checked_sub(x).unwrap()',t.source('rust',True))
        self.assertNotIn('DURIR',t.source('c'))
        self.assertNotIn('DURIR',t.source('rust'))

if __name__=='__main__': unittest.main()
