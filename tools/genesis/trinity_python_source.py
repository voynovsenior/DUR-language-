#!/usr/bin/env python3
"""Independent representable-domain Python import witnesses.

Only fixed, trusted metadata-free Python fragments are executed. This lane
deliberately avoids Python's unbounded overflow and floor-division differences;
it is not a proof of arbitrary Python equivalence.
"""
import json
import itertools
from pathlib import Path
import subprocess
import sys
import tempfile
import argparse

import trinity as t
import trinity_ir4 as ir4
import trinity_ir5 as ir5
import trinity_ir6 as ir6
import trinity_recovery as tr

PARAMS={n:ir6.PARAMS[n] for n in ('band','bor','bxor','bnot','nestedmask','masklocal','callbit')}
PARAMS.update(literalmask='x',nestedbranch='xy')
NAMES=tuple(PARAMS)
SOURCE={
    'band':'    return x & y',
    'bor':'    return x | y',
    'bxor':'    return x ^ y',
    'bnot':'    return ~x',
    'nestedmask':'    return ~(~((x & y) | (x ^ y)))',
    'masklocal':'    a: int = x ^ y\n    if a < 0:\n        return ~a\n    else:\n        return a & y',
    'callbit':'    return ~bxor(x, y)',
    'literalmask':'    return x ^ -9223372036854775808',
    'nestedbranch':'    if x < 0:\n        if y >= 0:\n            return x & y\n        else:\n            return ~y\n    else:\n        if y <= 0:\n            return x | y\n        else:\n            return x ^ y',

}


def source(mutant=False):
    lines=['def main() -> int:', '    return 0', '']
    for name in NAMES:
        body=SOURCE[name]
        if mutant and name=='bxor': body=body.replace('x ^ y','x | y')
        params=', '.join(p+': int' for p in PARAMS[name])
        lines.extend([f'def {name}({params}) -> int:',body,''])
    return '\n'.join(lines)+'\n'


def expected(name,args,mutant=False):
    if name=='literalmask':
        value=ir6.bits('xor',args[0],ir6.t.MIN)
    elif name=='nestedbranch':
        x,y=args
        if x<0:
            value=ir6.bits('and',x,y) if y>=0 else ir6.bits('not',y)
        else:
            value=ir6.bits('or',x,y) if y<=0 else ir6.bits('xor',x,y)
    else:
        return ir6.expected(name,args,mutant=mutant)
    return {'value':str(value)}


def cases():
    return [(n,args,expected(n,args)) for n,params in PARAMS.items()
            for args in itertools.product(ir6.EDGES,repeat=len(params))]


def actual_python(path,rows):
    """Run exact input text through Python in an isolated subprocess."""
    wd=path.parent
    runner=wd/'original_runner.py'
    lines=['import runpy','from pathlib import Path',
           'module = runpy.run_path(str(Path(__file__).with_name('+repr(path.name)+')))']
    for name,args,_ in rows:
        lines.extend([f'value = module[{name!r}](*{args!r})',
                      'if type(value) is not int: raise ValueError("not exact int")',
                      'print(value)'])
    runner.write_bytes(('\n'.join(lines)+'\n').encode('ascii'))
    return t.parse_output(t.run([sys.executable,'-I','-B',runner],wd),len(rows))


def suite(binary,cc,rustc,llvm_bin,mutant=False):
    rows=cases()
    original=[e for _,_,e in rows]
    altered=[expected(n,a,mutant=mutant) for n,a,_ in rows]
    if any('trap' in e for e in original+altered):
        raise ValueError('unsafe native Python domain')
    intended={i for i,(a,b) in enumerate(zip(original,altered)) if a!=b}
    out={'binary_sha256':t.digest(binary.read_bytes()),'vectors':len(rows),
         'negative_control':mutant,'expected_mismatches':len(intended),
         'observations':{},'roundtrips':{},'passed':True}
    def compare(key,values):
        errors={i for i,(a,b) in enumerate(zip(values,original)) if a!=b}
        unexpected={i for i,(a,b) in enumerate(zip(values,altered)) if a!=b}
        passed=len(values)==len(rows) and errors==intended and not unexpected
        out['observations'][key]={'tested':len(values),'mismatches':len(errors),
                                  'unexpected_indices':sorted(unexpected | (errors^intended))[:10],
                                  'passed':passed}
        out['passed'] &= passed
    with tempfile.TemporaryDirectory(prefix='dur-python-import-') as tmp:
        wd=Path(tmp);src=wd/'input.py';src.write_bytes(source(mutant).encode('ascii'))
        out['source_sha256']=t.digest(src.read_bytes())
        compare('actual_python_source',actual_python(src,rows))
        t.run([binary,'import-source',src,'--from','python','--out','imported.dur'],wd)
        t.run([binary,'ir','imported.dur','--out','fixture.durir'],wd)
        wire=(wd/'fixture.durir').read_bytes()
        if wire.splitlines()[0]!=b'DURIR 6 i64-checked': raise ValueError('not canonical imported IR6')
        def vm_values(directory):
            return [ir5.vm(binary,directory,n,a) for n,a,_ in rows]
        compare('imported_vm',vm_values(wd))
        for target,values in ir4.execute_exports(binary,wd,rows,cc,rustc):
            compare('imported_'+target,values)
        compare('imported_llvm_host',ir6.llvm_results(binary,wd,rows,cc,llvm_bin))
        route=wd/'recover';route.mkdir()
        t.run([binary,'recover',wd/'fixture.durir','--out','recovered.dur'],route)
        restored=t.run([binary,'ir','recovered.dur'],route)
        (route/'fixture.durir').write_bytes(restored)
        equal=tr.structural_ir(wire)==tr.structural_ir(restored)
        out['roundtrips']['recover']=equal;out['passed'] &= equal
        compare('recovered_vm',vm_values(route))
    if mutant and not intended: out['passed']=False
    return out


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--dur',type=Path,required=True)
    p.add_argument('--cc',default='cc');p.add_argument('--rustc',default='rustc')
    p.add_argument('--llvm-bin',type=Path);p.add_argument('--negative-control',action='store_true')
    p.add_argument('--report',type=Path)
    a=p.parse_args()
    try:
        report=suite(a.dur.resolve(strict=True),a.cc,a.rustc,a.llvm_bin,a.negative_control)
    except (ValueError,OSError,subprocess.SubprocessError,KeyError) as e:
        report={'passed':False,'error':str(e)}
    text=json.dumps(report,indent=2,sort_keys=True)+'\n'
    if a.report: a.report.write_text(text,encoding='utf-8')
    print(text,end='')
    return 0 if report['passed'] else 1


if __name__=='__main__': sys.exit(main())
