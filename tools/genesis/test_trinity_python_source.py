from pathlib import Path
import tempfile
import unittest
import trinity_python_source as s

class PythonSourceTests(unittest.TestCase):
    def test_domain_and_original_execution(self):
        rows=s.cases()
        self.assertEqual(len(rows),869)
        self.assertEqual(len({(n,a) for n,a,_ in rows}),869)
        self.assertTrue(all('value' in e for _,_,e in rows))
        with tempfile.TemporaryDirectory() as tmp:
            src=Path(tmp)/'input.py';src.write_bytes(s.source().encode('ascii'))
            self.assertEqual(s.actual_python(src,rows),[e for _,_,e in rows])

    def test_actual_mutant_execution(self):
        rows=s.cases()
        expected=[s.expected(n,a,mutant=True) for n,a,_ in rows]
        self.assertEqual(sum(e!=want for (_,_,e),want in zip(rows,expected)),164)
        with tempfile.TemporaryDirectory() as tmp:
            src=Path(tmp)/'input.py';src.write_bytes(s.source(True).encode('ascii'))
            self.assertEqual(s.actual_python(src,rows),expected)

if __name__=='__main__':unittest.main()
