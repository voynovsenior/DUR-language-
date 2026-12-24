"""Independent L4 pure typed i64 neutral proof and replay controls."""
import itertools
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
import verify_ir_equivalence as l4


def leaf(rows,arity=1,name='f'):
    sig=''.join(f' a{i}:i64' for i in range(arity))
    body='\n'.join(rows)
    selected=f'fn {name} 0 1 i64{sig}\n{body}\nret\nend\n'
    main='fn main 2 3 i64\nconst 0\nret\nend\n'
    return ('DURIR 8 i64-bool-checked\n'+(selected if name=='main' else selected+main)).encode()


class TypedI64Proof(unittest.TestCase):
    def test_all_neutral_identities(self):
        for op,value,symmetric in [('add',0,True),('sub',0,False),('mul',1,True),('div',1,False),
                                   ('bitand',-1,True),('bitor',0,True),('bitxor',0,True),('shl',0,False),('shr',0,False)]:
            with self.subTest(op=op):
                b=leaf(['arg 0',f'const {value}',op]);a=leaf(['arg 0'])
                r=l4.compare(b,a,'f')
                self.assertEqual((r['status'],r['profile'],r['before_ir_version']),('VERIFIED_EQUIVALENT',l4.TYPED_PROFILE,8),r)
                self.assertEqual(sum(r['before_rewrites'].values()),1)
                if symmetric:
                    self.assertEqual(l4.compare(leaf([f'const {value}','arg 0',op]),a,'f')['status'],'VERIFIED_EQUIVALENT')

    def test_preserve_first_fault_order_and_nonidentity(self):
        left=['arg 0','arg 1','div'];right=['arg 0','arg 1','shl']
        b=leaf(['const 0']+left+right+['add','add','const 1','mul'],2)
        a=leaf(left+right+['add'],2)
        self.assertEqual(l4.compare(b,a,'f')['status'],'VERIFIED_EQUIVALENT')
        for before,after in [(leaf(left+right+['add'],2),leaf(right+left+['add'],2)),
                             (leaf(left+['const 0','mul'],2),leaf(['const 0'],2)),
                             (leaf(['arg 0','const -1','div']),leaf(['arg 0'])),
                             (leaf(['arg 0','const 64','shl']),leaf(['arg 0'])),
                             (leaf(['arg 0','arg 0','sub']),leaf(['const 0']))]:
            self.assertEqual(l4.compare(before,after,'f')['status'],'UNKNOWN')

    def test_fail_closed_and_cross_profile(self):
        good=leaf(['arg 0'])
        for bad in [good.replace(b'i64 a0:i64',b'bool a0:i64'),good.replace(b'a0:i64',b'a0:bool'),
                    good.replace(b'arg 0',b'bool true'),good.replace(b'arg 0',b'arg 1'),
                    good.replace(b'arg 0',b'arg 00'),good.replace(b'arg 0',b'const 9223372036854775808'),
                    good.replace(b'arg 0',b'const -0'),good.replace(b'arg 0',b'call 0'),
                    good.replace(b'arg 0',b'arg 0\nbind 0\nlocal 0'),
                    good.replace(b'arg 0',b'arg 0\nconst 0\neq\nbrfalse 4\nret'),
                    good.replace(b'arg 0\nret',b'arg 0'),good.replace(b'arg 0\nret',b'arg 0\nret\nret'),
                    good.replace(b'arg 0\nret',b'arg 0\nret\narg 0'),good.replace(b'arg 0',b'arg 0\narg 0'),
                    good.replace(b'fn f 0 1',b'fn f 00 1'),good.replace(b'fn main',b'fn extra'),
                    good.replace(b'const 0\nret\nend',b'const 1\nret\nend'), good+b'\n',
                    leaf(['arg 0']+['neg']*4095),leaf(['arg 0'],17),
                    b'DURIR 1 i64-checked\nfn f 0 1 a\narg 0\nend\nfn main 2 3\nconst 0\nend\n']:
            with self.subTest(bad=bad[:100]):self.assertEqual(l4.compare(good,bad,'f')['status'],'UNKNOWN')
        deep=leaf(['arg 0']+['neg']*4094)
        self.assertEqual(l4.compare(deep,deep,'f')['status'],'VERIFIED_EQUIVALENT')

    @unittest.skipUnless(os.environ.get('GENESIS_SENTINEL_DUR'),'actual compiler gate')
    def test_actual_compiler_replay_vm_boundary(self):
        cli=Path(os.environ['GENESIS_SENTINEL_DUR']).resolve(strict=True)
        srcs={'before':'int f(int x,int y){return 0+(x/y)*1;} int main(){return 0;}','after':'int f(int x,int y){return x/y;} int main(){return 0;}','mutant':'int f(int x,int y){return 0;} int main(){return 0;}'}
        with tempfile.TemporaryDirectory() as td:
            paths={};sources={}
            for k,src in srcs.items():
                p=Path(td)/(k+'.dur');p.write_text(src);sources[k]=p;paths[k]=p.with_suffix('.durir')
                subprocess.run([cli,'typed','ir',p,'--out',paths[k]],check=True,capture_output=True,timeout=10)
            r=l4.compare_files(paths['before'],paths['after'],'f',cli,sources['before'],sources['after'])
            self.assertEqual((r['status'],r['profile'],r['source_replay_match']),('VERIFIED_EQUIVALENT',l4.TYPED_PROFILE,True),r)
            self.assertEqual(l4.compare_files(paths['before'],paths['mutant'],'f')['status'],'UNKNOWN')
            wrong=l4.compare_files(paths['before'],paths['after'],'f',cli,sources['mutant'],sources['after'])
            self.assertEqual((wrong['status'],wrong['source_replay_match']),('UNKNOWN',False))
            for x,y in itertools.product((-(1<<63),-1,0,1,(1<<63)-1),repeat=2):
                observed=[]
                for k in ('before','after'):
                    cp=subprocess.run([cli,'typed','run',paths[k],'--function','f','--arg',str(x),'--arg',str(y)],capture_output=True,timeout=10)
                    r=json.loads(cp.stdout)
                    observed.append((r.get('outcome'),r.get('value'),(r.get('trap') or {}).get('kind')))
                self.assertEqual(observed[0],observed[1],(x,y))
                if y==0:self.assertEqual(observed[0][2],'division_by_zero')
                elif x==-(1<<63) and y==-1:self.assertEqual(observed[0][2],'overflow')
                else:
                    want=abs(x)//abs(y)*(-1 if (x<0)!=(y<0) else 1)
                    self.assertEqual(observed[0][1],{'int':str(want)})

if __name__=='__main__':unittest.main()
