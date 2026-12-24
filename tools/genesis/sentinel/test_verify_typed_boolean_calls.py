"""Independent exact Bool call graph proof/negative controls."""
import itertools
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
import verify_typed_boolean_equivalence as v


def wire(functions):
    allf=dict(functions)
    allf['main']=(0,['const 0','ret'])
    out=['DURIR 8 i64-bool-checked']
    for name,(n,rows) in sorted(allf.items()):
        ty='i64' if name=='main' else 'bool'
        out.append(f'fn {name} 0 1 {ty}'+''.join(f' p{i}:bool' for i in range(n)))
        out.extend(rows+['end'])
    return ('\n'.join(out)+'\n').encode()


class BoolCalls(unittest.TestCase):
    def test_two_argument_order_and_mutant(self):
        f={'helper':(2,['arg 0','not','arg 1','eq','ret']), 'proof':(2,['arg 0','arg 1','call 0','ret'])}
        baseline=wire(f)
        inline=wire({'proof':(2,['arg 0','not','arg 1','eq','ret'])})
        result=v.compare(baseline,inline,'proof')
        self.assertEqual((result['status'],result['profile'],result['checked_inputs']),('VERIFIED',v.CALL_PROFILE,4))
        self.assertEqual((result['before_functions'],result['before_expanded_operations']),(2,9))
        swapped=dict(f);swapped['helper']=(2,['arg 0','arg 1','eq','ret'])
        r=v.compare(baseline,wire(swapped),'proof')
        self.assertEqual(r['status'],'FAILED')
        a,b=r['counterexample']['args'];self.assertNotEqual((not a)==b,a==b)

    def test_eight_input_oracle_local_and_branch(self):
        # Branch on the parity of all eight inputs; one arm calls a pure
        # helper with false, the other returns false directly.
        parity=['arg 0']+[row for i in range(1,8) for row in (f'arg {i}','ne')]
        rows=parity+['bind 0','local 0','brfalse 21','bool false','call 0','ret','bool false','ret']
        rows[len(parity)+2]=f'brfalse {len(parity)+6}'
        f={'helper':(1,['arg 0','not','ret']),'proof':(8,rows)}
        data=wire(f);fs,_,_=v.parse_module(data,'proof',True)
        inline=wire({'proof':(8,parity+['ret'])})
        r=v.compare(data,inline,'proof');self.assertEqual((r['status'],r['checked_inputs']),('VERIFIED',256))
        module=list(fs.values())
        for args in itertools.product((False,True),repeat=8):
            self.assertEqual(v.evaluate(fs['proof'][1],args,module),sum(args)%2==1)

    def test_nullary_nested_and_resource_caps(self):
        def chain(n):
            f={'a00':(0,['bool true','ret'])}
            # a00..aNN all sort before main. Two calls each, constant value.
            for i in range(1,n):f[f'a{i:02}']=(0,[f'call {i-1}',f'call {i-1}','eq','ret'])
            f['proof']=(0,[f'call {n-1}','ret']);return wire(f)
        inline=wire({'proof':(0,['bool true','ret'])})
        self.assertEqual(v.compare(chain(9),inline,'proof')['status'],'VERIFIED')
        self.assertEqual(v.compare(chain(12),inline,'proof')['status'],'UNSUPPORTED')
        self.assertEqual(v.compare(chain(17),inline,'proof')['status'],'UNSUPPORTED')

    def test_fail_closed_malformed_and_dead_branches(self):
        good=wire({'helper':(1,['arg 0','ret']),'proof':(1,['arg 0','call 0','ret'])})
        for bad in [
          good.replace(b'call 0',b'call 1'), # main
          good.replace(b'call 0',b'call 2'), # recursive
          good.replace(b'call 0',b'call 99'),
          good.replace(b'call 0',b'call 00'),
          good.replace(b'arg 0\ncall 0',b'call 0'),
          good.replace(b'fn helper 0 1 bool p0:bool',b'fn helper 0 1 bool p0:i64'),
          good.replace(b'arg 0\ncall 0',b'arg 0'), # unreachable helper
          wire({'helper':(1,['arg 0','call 2','ret']),'proof':(1,['arg 0','call 0','ret'])}),
          wire({'helper':(1,['arg 0','ret']),'proof':(1,['bool true','brfalse 5','arg 0','call 0','ret','call 99','ret'])}),
          wire({'helper':(1,['arg 0','ret']),'proof':(1,['bool true','brfalse 5','arg 0','call 0','ret','call 0','ret'])}),
        ]:
            with self.subTest(bad=bad):self.assertEqual(v.compare(good,bad,'proof')['status'],'UNSUPPORTED')

    @unittest.skipUnless(os.environ.get('GENESIS_SENTINEL_DUR'),'actual compiler gate')
    def test_real_compiler_wire_vm(self):
        cli=os.environ['GENESIS_SENTINEL_DUR']
        sources={
            'before':'bool invert(bool x){return !x;} bool proof(bool a,bool b){bool r=invert(a);if(b){return r;}else{return invert(r);}} int main(){return 0;}',
            'after':'bool proof(bool a,bool b){return a!=b;} int main(){return 0;}',
            'mutant':'bool proof(bool a,bool b){return a==b;} int main(){return 0;}',
        }
        with tempfile.TemporaryDirectory() as td:
            paths={}
            for k,src in sources.items():
                p=Path(td)/(k+'.dur');p.write_text(src);paths[k]=p.with_suffix('.durir')
                subprocess.run([cli,'typed','ir',str(p),'--out',str(paths[k])],check=True,capture_output=True,timeout=10)
            self.assertEqual(v.compare_files(paths['before'],paths['after'],'proof')['status'],'VERIFIED')
            self.assertEqual(v.compare_files(paths['before'],paths['mutant'],'proof')['status'],'FAILED')
            for a,b in itertools.product((False,True),repeat=2):
                for k in sources:
                    r=json.loads(subprocess.run([cli,'typed','run',str(paths[k]),'--function','proof','--arg',str(a).lower(),'--arg',str(b).lower()],check=True,capture_output=True,timeout=10).stdout)
                    self.assertEqual(r['value'],{'bool': (a==b) if k=='mutant' else (a!=b)})

if __name__=='__main__':unittest.main()
