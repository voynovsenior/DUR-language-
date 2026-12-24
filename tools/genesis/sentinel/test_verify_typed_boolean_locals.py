"""Bounded L4 Bool root immutable binding proofs and adversarial controls."""
import itertools
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

import verify_typed_boolean_equivalence as v
from test_verify_typed_boolean_tree import wire, encode, tree, T, F


class LocalProof(unittest.TestCase):
    def test_root_bindings_and_tree_exhaustive(self):
        prefix = ['arg 0', 'arg 1', 'ne', 'bind 0', 'local 0', 'not', 'bind 1']
        layout = tree(['local 1'], ('leaf', ['local 0']), T)
        compiled = wire(prefix + encode(layout, len(prefix)))
        simple = wire(['arg 0', 'arg 1', 'ne', 'ret'])
        report = v.compare(compiled, simple, 'proof')
        self.assertEqual((report['status'], report['profile'], report['checked_inputs']),
                         ('VERIFIED', v.LOCAL_PROFILE, 4))
        self.assertEqual(report['truth_table_sha256'], report['candidate_truth_table_sha256'])
        n, ops = v.parse(compiled, 'proof')
        for a,b in itertools.product((False, True), repeat=n):
            self.assertEqual(v.evaluate(ops, (a,b)), a != b)
        mutant = wire(prefix + encode(tree(['local 1'], T, F), len(prefix)))
        self.assertEqual(v.compare(compiled, mutant, 'proof')['counterexample'],
                         {'args':[False,False], 'before':False, 'after':True})

    def test_full_domain_and_local_limit(self):
        prefix = [part for i in range(8) for part in (f'arg {i}', f'bind {i}')]
        # 16 binding instructions + 8 reads + 7 binary ops + ret.
        rows = prefix + ['local 0'] + [part for i in range(1,8) for part in (f'local {i}', 'ne')] + ['ret']
        lhs = wire(rows, 8)
        rhs = wire(['arg 0'] + [part for i in range(1,8) for part in (f'arg {i}', 'ne')] + ['ret'],8)
        self.assertEqual(v.compare(lhs,rhs,'proof')['checked_inputs'],256)
        self.assertEqual(v.compare(lhs,rhs,'proof')['status'],'VERIFIED')
        n,ops = v.parse(lhs,'proof')
        for args in itertools.product((False,True),repeat=n):
            self.assertEqual(v.evaluate(ops,args),sum(args)%2==1)
        many = [part for i in range(127) for part in ('bool true', f'bind {i}')] + ['local 126', 'ret']
        self.assertEqual(len(many),256)
        self.assertEqual(v.compare(wire(many,0),wire(['bool true','ret'],0),'proof')['status'],'VERIFIED')
        self.assertEqual(v.compare(wire(many[:-2]+['local 126','not','ret'],0),rhs,'proof')['status'],'UNSUPPORTED')

    def test_malformed_and_dead_branch_bindings_refuse(self):
        good=wire(['arg 0','bind 0','local 0','ret'])
        for rows in [
            ['local 0','ret'], ['arg 0','bind 1','local 1','ret'],
            ['arg 0','bind 0','arg 1','bind 0','local 0','ret'],
            ['arg 0','arg 1','bind 0','local 0','ret'], ['bind 0','bool true','ret'],
            ['arg 0','bind 00','local 0','ret'], ['arg 0','bind 0','local 00','ret'],
            ['arg 0','bind 0','local 1','ret'], ['arg 0','bind -1','bool true','ret'],
            ['const 0','bind 0','local 0','ret'], ['call 0','bind 0','local 0','ret'],
            ['bool true','brfalse 4','bool true','ret','bool false','bind 0','local 0','ret'],
            ['bool true','brfalse 6','bool true','bind 0','local 0','ret','bool false','ret'],
            ['arg 0','bind 0','bool true','brfalse 6','local 0','ret','local 1','ret'],
            ['arg 0','bind 0','bool true','brfalse 6','local 0','ret','arg 1','bind 1','local 1','ret'],
        ]:
            with self.subTest(rows=rows):
                self.assertEqual(v.compare(good,wire(rows),'proof')['status'],'UNSUPPORTED')

    @unittest.skipUnless(os.environ.get('GENESIS_SENTINEL_DUR'),'actual compiler gate')
    def test_actual_compiler_and_vm_oracle(self):
        compiler=os.environ['GENESIS_SENTINEL_DUR']
        variants={
            'local':'bool x=a!=b; bool y=!x; if(y){return c;}else{return !c;}',
            'plain':'if(a==b){return c;}else{return !c;}',
            'mutant':'bool x=a==b; bool y=!x; if(y){return c;}else{return !c;}',
        }
        with tempfile.TemporaryDirectory() as td:
            paths={}
            for k,body in variants.items():
                src=Path(td)/(k+'.dur'); paths[k]=src.with_suffix('.durir')
                src.write_text(f'bool proof(bool a,bool b,bool c){{{body}}} int main(){{return 0;}}')
                p=subprocess.run([compiler,'typed','ir',str(src),'--out',str(paths[k])],capture_output=True,timeout=10)
                self.assertEqual(p.returncode,0,p.stderr)
            self.assertEqual(v.compare_files(paths['local'],paths['plain'],'proof')['status'],'VERIFIED')
            self.assertEqual(v.compare_files(paths['local'],paths['mutant'],'proof')['status'],'FAILED')
            for args in itertools.product((False,True),repeat=3):
                a,b,c=args
                for k in variants:
                    cmd=[compiler,'typed','run',str(paths[k]),'--function','proof']
                    for arg in args: cmd+=['--arg',str(arg).lower()]
                    result=json.loads(subprocess.run(cmd,check=True,capture_output=True,timeout=10).stdout)
                    expected=(c if a==b else not c) if k!='mutant' else (not c if a==b else c)
                    self.assertEqual(result['value'],{'bool':expected})


if __name__=='__main__':
    unittest.main()
