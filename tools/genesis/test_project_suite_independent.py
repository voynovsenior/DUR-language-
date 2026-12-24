"""Independent actual locked-project test runner and direct VM cross-checks."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

FUEL=65536
ENV='GENESIS_PROJECT_DUR'


@unittest.skipUnless(os.environ.get(ENV),'set exact trusted dur-genesis executable')
class IndependentProjectSuite(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='dpm suite independent ')
        self.addCleanup(self.temp.cleanup)
        self.wd=Path(self.temp.name)
        self.dur=Path(os.environ[ENV]).resolve(strict=True)
        self.project=self.wd/'suite-demo'
        self.source=self.project/'main.dur'

    def command(self,*args,ok=None):
        p=subprocess.run([self.dur,*map(str,args)],cwd=self.wd,capture_output=True,timeout=60)
        if ok is True:self.assertEqual(p.returncode,0,p.stderr)
        if ok is False:self.assertNotEqual(p.returncode,0,p.stdout)
        return p

    def init(self,body,build=False):
        self.command('new',self.project,ok=True)
        self.source.write_bytes((body+'\n').encode('ascii'))
        self.command('project','lock',self.project,ok=True)
        if build:self.command('project','build',self.project,ok=True)

    def inputs(self):
        return {p.name:p.read_bytes() for p in self.project.iterdir() if p.is_file()}

    def report(self,passed):
        before=self.inputs()
        p=self.command('project','test',self.project,ok=passed)
        result=json.loads(p.stdout)
        second=self.command('test',self.project,ok=passed)
        self.assertEqual(second.stdout,p.stdout)
        self.assertEqual(self.inputs(),before)
        self.assertEqual(result['profile'],'genesis-project-test-v1')
        self.assertEqual(result['status'],'passed' if passed else 'failed')
        self.assertEqual(result['fuel_per_test'],FUEL)
        self.assertEqual(result['max_tests'],32)
        self.assertEqual(result['total'],len(result['tests']))
        self.assertEqual(result['passed']+result['failed'],result['total'])
        self.assertEqual(result['fuel_used'],sum(row['fuel_used'] for row in result['tests']))
        names=[row['name'] for row in result['tests']]
        self.assertEqual(names,sorted(names))
        return result

    def assert_vm_matches(self,report):
        wire=self.project/'project.durir'
        for row in report['tests']:
            raw=self.command('run',wire,'--function',row['name'],'--fuel',FUEL,ok=True)
            observed=json.loads(raw.stdout)
            self.assertEqual(observed['profile'],'genesis-vm-v1')
            for key in ('outcome','fuel_used'):
                self.assertEqual(observed[key],row[key],row)
            if row['outcome']=='returned':
                self.assertEqual(observed['value'],row['value'],row)
            else:
                self.assertEqual(observed['trap'],row['trap'],row)

    def test_exact_mixed_suite_continues_after_expensive_test_and_traps(self):
        # Acyclic binary call tree: cost burn0=1, cost burn(n)=2*cost(n-1)+3.
        # burn14 fits the static 65,536 expanded-call budget; the project
        # runner must charge all 65,534 operations and continue thereafter.
        functions=['int main(){return 999;}','int test_z_after(){return 0;}',
                   'int burn0(){return 0;}']
        for n in range(1,15):
            functions.append(f'int burn{n}(){{return burn{n-1}()+burn{n-1}();}}')
        functions += [
            'int test_g_expensive(){return burn14();}',
            'int test_f_lazy(){if(true || (1/0>0)){return 0;}else{return 9;}}',
            'int test_e_shift(){return 1<<64;}',
            'int test_d_overflow(){return 9223372036854775807+1;}',
            'int test_c_divzero(){return 1/0;}',
            'int test_b_nonzero(){return 7;}',
            'int test_a_pass(){return 0;}',
        ]
        self.init('\n'.join(functions),build=True)
        r=self.report(False)
        expected=[
            ('test_a_pass','passed','0',1),
            ('test_b_nonzero','failed','7',1),
            ('test_c_divzero','failed','division_by_zero',3),
            ('test_d_overflow','failed','overflow',3),
            ('test_e_shift','failed','invalid_shift',3),
            ('test_f_lazy','passed','0',6),
            ('test_g_expensive','passed','0',FUEL-2),
            ('test_z_after','passed','0',1),
        ]
        self.assertEqual((r['total'],r['passed'],r['failed'],r['fuel_used']),(8,4,4,FUEL+16))
        actual=[(row['name'],row['status'],row.get('value',row.get('trap',{}).get('kind')),row['fuel_used'])
                for row in r['tests']]
        self.assertEqual(actual,expected)
        self.assert_vm_matches(r)

    def test_all_pass_and_no_implicit_artifact(self):
        self.init('int test_b(){if(false && (1/0>0)){return 7;}else{return 0;}}\n'
                  'int test_a(){return 0;}\nint main(){return 99;}')
        r=self.report(True)
        self.assertEqual((r['total'],r['passed'],r['failed'],r['fuel_used']),(2,2,0,7))
        self.assertEqual([x['name'] for x in r['tests']],['test_a','test_b'])
        self.assertFalse((self.project/'project.durir').exists())

    def test_exactly_32_tests_admitted(self):
        self.init('\n'.join(f'int test_{i:02}(){{return 0;}}' for i in reversed(range(32)))+'\nint main(){return 0;}')
        result=self.report(True)
        self.assertEqual((result['total'],result['passed'],result['failed'],result['fuel_used']),(32,32,0,32))

    def test_stale_source_and_corrupt_lock_no_report(self):
        self.init('int test_a(){return 0;} int main(){return 0;}')
        good=self.source.read_bytes();self.source.write_bytes(good.replace(b'return 0',b'return 1',1))
        p=self.command('project','test',self.project,ok=False)
        self.assertEqual(p.stdout,b'')
        self.source.write_bytes(good)
        lock=self.project/'dur.lock';raw=lock.read_bytes();lock.write_bytes(raw+b'\n')
        p=self.command('project','test',self.project,ok=False)
        self.assertEqual(p.stdout,b'')
        self.assertEqual(lock.read_bytes(),raw+b'\n')

    def test_static_overbudget_refuses_before_project_lock(self):
        self.command('new',self.project,ok=True)
        functions=['int main(){return 0;}','int burn0(){return 0;}']
        for n in range(1,16):
            functions.append(f'int burn{n}(){{return burn{n-1}()+burn{n-1}();}}')
        functions.append('int test_overbudget(){return burn15();}')
        self.source.write_bytes(('\n'.join(functions)+'\n').encode('ascii'))
        p=self.command('project','lock',self.project,ok=False)
        self.assertIn(b'expanded call budget',p.stderr)
        self.assertFalse((self.project/'dur.lock').exists())
        self.assertEqual(self.command('project','test',self.project,ok=False).stdout,b'')

    def test_discovery_bounds_refuse_without_execution_report(self):
        fixtures=[
            'int main(){return 0;}',
            'int test_a(int x){return x;} int main(){return 0;}',
            '\n'.join(f'int test_{i:02}(){{return 0;}}' for i in range(33))+'\nint main(){return 0;}',
        ]
        for n,body in enumerate(fixtures):
            self.project=self.wd/f'bad-suite-{n}'
            self.source=self.project/'main.dur'
            with self.subTest(case=n):
                self.init(body)
                p=self.command('project','test',self.project,ok=False)
                self.assertEqual(p.stdout,b'')
                self.assertFalse((self.project/'project.durir').exists())


if __name__=='__main__':unittest.main()
