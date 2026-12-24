import unittest
import acceptance24 as a

class TypedForeignOracle(unittest.TestCase):
    def test_typed_cells(self):
        self.assertFalse(a.same(True,1))
        self.assertIs(a.value({'profile':'genesis-typed-vm-v1','outcome':'returned','value':{'bool':False}}),False)
        self.assertEqual(a.value({'profile':'genesis-typed-vm-v1','outcome':'returned','value':{'int':str(a.MIN)}}),a.MIN)
        for cell in ({'bool':1},{'int':1},{'int':'01'},{'int':str(a.MAX+1)}):
            with self.assertRaises((ValueError,TypeError)):
                a.value({'profile':'genesis-typed-vm-v1','outcome':'returned','value':cell})

    def test_full_bool_grids_and_mutation(self):
        for lang in ('python','go'):
            rows=a.cases(lang)
            self.assertEqual(len(rows),89)
            self.assertEqual(len({(n,v) for n,v,_ in rows}),89)
            self.assertEqual(sum(not a.same(w,a.oracle(n,v,lang,True)) for n,v,w in rows),8)
            for x in a.BOOL:
                for y in a.BOOL:
                    self.assertIs(a.oracle('both',(x,y),lang),x and y)
                    self.assertIs(a.oracle('either',(x,y),lang),x or y)
                    for z in a.BOOL:
                        self.assertIs(a.oracle('assoc',(x,y,z),lang),x or (y and z))

    def test_native_driver_preserves_original_bodies(self):
        original=a.PYTHON;self.assertTrue(a.native_source(original,'python',a.cases('python')).startswith(original))
        expected=a.GO.replace('func main() int64','func foreign_entry() int64',1).replace('package main\n','package main\nimport "fmt"\n',1)
        self.assertTrue(a.native_source(a.GO,'go',a.cases('go')).startswith(expected))
        self.assertNotEqual(a.mutated(a.GO,'go'),a.GO)
        self.assertNotEqual(a.mutated(a.PYTHON,'python'),a.PYTHON)

    def test_boundary_inputs(self):
        self.assertEqual(len(a.EDGES),9)
        self.assertEqual(a.EDGES[0],a.MIN);self.assertEqual(a.EDGES[-1],a.MAX)
        for l in ('python','go'):
            self.assertEqual(a.oracle('main',(),l),17)
            self.assertEqual(a.oracle('main',(),l,True),42)

if __name__=='__main__':unittest.main()
