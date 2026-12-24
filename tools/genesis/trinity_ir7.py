#!/usr/bin/env python3
"""Independent mathematical IR7 signed shifts differential corpus; not a proof."""
import argparse
import itertools
import json
from pathlib import Path
import subprocess
import sys
import tempfile

import trinity as t
import trinity_ir4 as ir4
import trinity_ir5 as ir5
import trinity_ir6 as ir6
import trinity_recovery as tr
import trinity_vm as tv

MOD=2**64
DIRECT_LHS=(t.MIN,t.MIN+1,-1,0,1,t.MAX-1,t.MAX)
COUNTS=tuple(range(64))+(t.MIN,-2,-1,64,65,t.MAX)
EDGE_LHS=(t.MIN,t.MIN+1,-6148914691236517206,-2,-1,0,1,2,6148914691236517205,t.MAX-1,t.MAX)
EDGE_COUNTS=(t.MIN,-1,0,1,2,7,31,32,62,63,64,t.MAX)
FN=('left','right','callright','leftfirst','countfirst','divfirst','guard','mixed')
BODY={
    'left':'return x << y;',
    'right':'return x >> y;',
    'callright':'return ~right(x, y);',
    'leftfirst':'return (x + 1) << (1 / y);',
    'countfirst':'return x << (y + 1);',
    'divfirst':'return (x / y) >> y;',
    'guard':'if (x == 0) { return 42; } else { if (y == -1) { return 73; } else { return x << y; } }',
    'mixed':'return (x >> y) + 1;',
}


class InvalidShift(ValueError):
    pass


def power_for(count):
    if not 0<=count<=63:
        raise InvalidShift
    return 2**count


def left(x,count):
    return ir4.checked(x*power_for(count))


def right(x,count,logical=False):
    p=power_for(count)
    # Independent reference derives floor division by a positive power, not
    # a host bit-shift. A deliberately altered oracle uses unsigned numerator
    # only when count>0, preserving signed identity at count zero.
    return ((x+MOD) if logical and x<0 and count>0 else x)//p


def reference(name,x,y,mutant=False):
    if name=='left': return left(x,y)
    if name=='right': return right(x,y,logical=mutant)
    if name=='callright': return -right(x,y,logical=mutant)-1
    if name=='leftfirst': return left(ir4.checked(x+1),ir5.qr(1,y)[0])
    if name=='countfirst': return left(x,ir4.checked(y+1))
    if name=='divfirst': return right(ir5.qr(x,y)[0],y)
    if name=='guard':
        if x==0: return 42
        if y==-1: return 73
        return left(x,y)
    if name=='mixed': return ir4.checked(right(x,y)+1)
    raise ValueError(name)


def expected(name,args,mutant=False):
    try: return {'value':str(reference(name,*args,mutant=mutant))}
    except OverflowError: return {'trap':'i64_overflow'}
    except ZeroDivisionError: return {'trap':'division_by_zero'}
    except InvalidShift: return {'trap':'invalid_shift'}


def cases():
    rows=[]
    for name in FN:
        vectors=itertools.product(DIRECT_LHS,COUNTS) if name in ('left','right') else itertools.product(EDGE_LHS,EDGE_COUNTS)
        rows.extend((name,args,expected(name,args)) for args in vectors)
    return rows


def source(mutant=False):
    lines=['int main() { return 0; }']
    for name in FN:
        body=BODY[name]
        if mutant and name=='right':
            # Signed arithmetic shift first checks count. For a valid nonzero
            # count, clear sign extension with a checked negative-left mask.
            # -1 * 2**(64-y) is signed representable exactly for y in 1..63.
            body='int r = x >> y; if (y == 0) { return r; } else { return r & ~((-1) << (64 - y)); }'
        lines.append(f'pure int {name}(int x, int y) {{ {body} }}')
    return '\n'.join(lines)+'\n'


def vm(binary,wd,name,args):
    raw=tv.observe(binary,wd,name,args)
    if raw.get('outcome')=='trapped':
        kind=raw.get('trap',{}).get('kind')
        if kind in ('division_by_zero','invalid_shift'):
            return {'trap':kind}
    return tv.normalize(raw)


def suite(binary,cc,rustc,llvm_bin,mutant=False,without_llvm=False):
    rows=cases()
    original=[e for _,_,e in rows]
    altered=[expected(n,a,mutant) for n,a,_ in rows]
    intended={i for i,(a,b) in enumerate(zip(original,altered)) if a!=b}
    out={'binary_sha256':t.digest(binary.read_bytes()),'vectors':len(rows),
         'oracle_overflows':original.count({'trap':'i64_overflow'}),
         'oracle_zero_division':original.count({'trap':'division_by_zero'}),
         'oracle_invalid_shift':original.count({'trap':'invalid_shift'}),
         'negative_control':mutant,'expected_mismatches':len(intended),'observations':{},
         'roundtrips':{},'llvm_requested':not without_llvm,'passed':True}
    def compare(key,values,collapsed=False):
        base=[ir5.collapse(e) if collapsed else e for e in original]
        goal=[ir5.collapse(e) if collapsed else e for e in altered]
        errors={i for i,(a,b) in enumerate(zip(values,base)) if a!=b}
        unexpected={i for i,(a,b) in enumerate(zip(values,goal)) if a!=b}
        passed=len(values)==len(rows) and errors==intended and not unexpected
        out['observations'][key]={'tested':len(values),'mismatches':len(errors),
                                  'unexpected_indices':sorted(unexpected | (errors^intended))[:10],
                                  'passed':passed}
        out['passed'] &= passed
    with tempfile.TemporaryDirectory(prefix='dur-ir7-') as tmp:
        base=Path(tmp);wd=base/'dur';wd.mkdir()
        (wd/'input.dur').write_bytes(source(mutant).encode('ascii'))
        t.run([binary,'ir','input.dur','--out','fixture.durir'],wd)
        wire=(wd/'fixture.durir').read_bytes()
        if wire.splitlines()[0]!=b'DURIR 7 i64-checked': raise ValueError('not canonical IR7')
        def vm_values(route): return [vm(binary,route,n,a) for n,a,_ in rows]
        compare('dur_vm',vm_values(wd))
        for target,values in ir4.execute_exports(binary,wd,rows,cc,rustc):
            compare('dur_'+target,values,True)
        if not without_llvm:
            compare('llvm_host',ir6.llvm_results(binary,wd,rows,cc,llvm_bin),True)
        for mode,lang,ext in [('recover',None,None),('canonical-c','c','c'),('canonical-rust','rust','rs')]:
            route=base/mode;route.mkdir()
            if mode=='recover':
                t.run([binary,'recover',wd/'fixture.durir','--out','restored.dur'],route)
            else:
                t.run([binary,'import',wd/('generated.'+ext),'--from',lang,'--ir',wd/'fixture.durir','--out','restored.dur'],route)
            restored=t.run([binary,'ir','restored.dur'],route)
            (route/'fixture.durir').write_bytes(restored)
            equal=tr.structural_ir(wire)==tr.structural_ir(restored)
            out['roundtrips'][mode]=equal;out['passed'] &= equal
            compare(mode+'_vm',vm_values(route))
    if mutant and not intended: out['passed']=False
    return out


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--dur',type=Path,required=True)
    p.add_argument('--cc',default='cc');p.add_argument('--rustc',default='rustc')
    p.add_argument('--llvm-bin',type=Path)
    p.add_argument('--without-llvm',action='store_true',help='explicitly skip native LLVM; limited coverage only')
    p.add_argument('--negative-control',action='store_true')
    p.add_argument('--report',type=Path)
    a=p.parse_args()
    try:
        report=suite(a.dur.resolve(strict=True),a.cc,a.rustc,a.llvm_bin,a.negative_control,a.without_llvm)
    except (ValueError,OSError,subprocess.SubprocessError,KeyError) as e:
        report={'passed':False,'error':str(e)}
    text=json.dumps(report,indent=2,sort_keys=True)+'\n'
    if a.report: a.report.write_text(text,encoding='utf-8')
    print(text,end='')
    return 0 if report['passed'] else 1


if __name__=='__main__': sys.exit(main())
