#!/usr/bin/env python3
"""Finite independent two's-complement IR6 differential witnesses, not a proof."""
import argparse
import ctypes
import itertools
import json
from pathlib import Path
import platform
import subprocess
import sys
import tempfile

import trinity as t
import trinity_ir4 as ir4
import trinity_ir5 as ir5
import trinity_recovery as tr
from llvm.build_object import build

WIDTH=64
MOD=2**WIDTH
EDGES=(t.MIN,t.MIN+1,-6148914691236517206,-7,-1,0,1,7,6148914691236517205,t.MAX-1,t.MAX)
PARAMS={'band':'xy','bor':'xy','bxor':'xy','bnot':'x','nestedmask':'xy',
        'masklocal':'xy','firstoverflow':'xy','firstzero':'xy','lazy':'xy','callbit':'xy'}
DUR={
    'band':'return x & y;',
    'bor':'return x | y;',
    'bxor':'return x ^ y;',
    'bnot':'return ~x;',
    'nestedmask':'return ~(~((x & y) | (x ^ y)));',
    'masklocal':'int a = x ^ y; if (a < 0) { return ~a; } else { return a & y; }',
    'firstoverflow':'return (x + 1) & (x / y);',
    'firstzero':'return (x / y) | (x + 1);',
    'lazy':'if (x == 0) { return 7; } else { if (y == 0) { return ~x; } else { return (x / y) ^ (~y); } }',
    'callbit':'return ~bxor(x, y);',
}
RUST={
    'band':'x & y','bor':'x | y','bxor':'x ^ y','bnot':'!x',
    'nestedmask':'!(!((x & y) | (x ^ y)))',
    'masklocal':'let a: i64 = x ^ y; if a < 0i64 { !a } else { a & y }',
    'firstoverflow':'x.checked_add(1i64).unwrap() & x.checked_div(y).unwrap()',
    'firstzero':'x.checked_div(y).unwrap() | x.checked_add(1i64).unwrap()',
    'lazy':'if x == 0i64 { 7i64 } else { if y == 0i64 { !x } else { x.checked_div(y).unwrap() ^ (!y) } }',
    'callbit':'!bxor(x, y)',
}


def bits(op,x,y=0):
    """Independent 64-bit digit oracle using arithmetic and truth tables.

    Avoid native bitwise operators completely; negative values are represented
    modulo 2**64, then interpreted as signed. This differs structurally from
    the compiler and Python target implementation.
    """
    a,b=x%MOD,y%MOD
    weight,total=1,0
    for _ in range(WIDTH):
        xa,yb=a%2,b%2
        if op=='and': digit=xa*yb
        elif op=='or': digit=1 if xa+yb else 0
        elif op=='xor': digit=(xa+yb)%2
        elif op=='not': digit=1-xa
        else: raise ValueError(op)
        total+=digit*weight
        a//=2; b//=2; weight*=2
    return total-MOD if total>=MOD//2 else total


def reference(name,x,y=None,mutant=False):
    if name=='band': return bits('and',x,y)
    if name=='bor': return bits('or',x,y)
    if name=='bxor': return bits('or' if mutant else 'xor',x,y)
    if name=='bnot': return bits('not',x)
    if name=='nestedmask':
        return bits('not',bits('not',bits('or',bits('and',x,y),bits('xor',x,y))))
    if name=='masklocal':
        a=bits('xor',x,y)
        return bits('not',a) if a<0 else bits('and',a,y)
    if name=='firstoverflow':
        left=ir4.checked(x+1)
        return bits('and',left,ir5.qr(x,y)[0])
    if name=='firstzero':
        left=ir5.qr(x,y)[0]
        return bits('or',left,ir4.checked(x+1))
    if name=='lazy':
        if x==0: return 7
        if y==0: return bits('not',x)
        return bits('xor',ir5.qr(x,y)[0],bits('not',y))
    if name=='callbit': return bits('not',reference('bxor',x,y,mutant=mutant))
    raise ValueError(name)


def expected(name,args,mutant=False):
    try: return {'value':str(reference(name,*args,mutant=mutant))}
    except OverflowError: return {'trap':'i64_overflow'}
    except ZeroDivisionError: return {'trap':'division_by_zero'}


def cases():
    return [(n,args,expected(n,args)) for n,params in PARAMS.items()
            for args in itertools.product(EDGES,repeat=len(params))]


def source(lang,mutant):
    if lang=='rust': lines=['fn main() -> i64 { 0i64 }']
    elif lang=='c': lines=['#include <stdint.h>','int64_t main(void) { return 0; }']
    elif lang=='dur': lines=['int main() { return 0; }']
    else: raise ValueError(lang)
    # Native C/Rust source-only fixtures are fixed language fragments, never
    # directly executed with UB operands. The compiler's imported checked
    # interpretation is compared to DUR, not C behavior for signed overflow.
    for name,params in PARAMS.items():
        if lang=='rust':
            signature=f"fn {name}("+', '.join(p+': i64' for p in params)+") -> i64"
            body=RUST[name]
        else:
            ty='int64_t' if lang=='c' else 'int'
            signature=('pure ' if lang=='dur' else '')+f"{ty} {name}("+', '.join(ty+' '+p for p in params)+")"
            body=DUR[name].replace('int a =','int64_t a =') if lang=='c' else DUR[name]
        if mutant and name=='bxor': body=body.replace('x ^ y','x | y')
        lines.append(f'{signature} {{ {body} }}')
    return '\n'.join(lines)+'\n'


def llvm_results(binary,wd,rows,cc,llvm_bin):
    host={('Linux','x86_64'):'x86_64-linux',('Linux','aarch64'):'arm64-linux',
          ('Darwin','arm64'):'arm64-macos'}[(platform.system(),platform.machine())]
    build(binary,wd/'fixture.durir',host,wd/'probe.o',llvm_bin)
    t.run([cc,'-dynamiclib' if host=='arm64-macos' else '-shared','probe.o','-o','probe.so'],wd)
    lib=ctypes.CDLL(str(wd/'probe.so'))
    result=[]
    for name,args,_ in rows:
        fn=getattr(lib,'dur3_'+name)
        fn.argtypes=[ctypes.c_int64]*len(args)+[ctypes.POINTER(ctypes.c_int64)]
        fn.restype=ctypes.c_int32
        sentinel=0x7efe123455aa7722
        value=ctypes.c_int64(sentinel)
        status=fn(*args,ctypes.byref(value))
        if status==0: result.append({'value':str(value.value)})
        elif status==1 and value.value==sentinel: result.append({'trap':'i64_overflow'})
        else: raise ValueError(f'bad LLVM ABI status/store: {status}, {value.value}')
    return result


def suite(binary,cc,rustc,llvm_bin,mutant=False,source_only=False,python_source_only=False):
    rows=cases()
    original=[e for _,_,e in rows]
    altered=[expected(n,a,mutant=mutant) for n,a,_ in rows]
    intended={i for i,(a,b) in enumerate(zip(original,altered)) if a!=b}
    out={'binary_sha256':t.digest(binary.read_bytes()),'vectors':len(rows),
         'oracle_overflows':sum(e=={'trap':'i64_overflow'} for e in original),
         'oracle_zero_division':sum(e=={'trap':'division_by_zero'} for e in original),
         'negative_control':mutant,'expected_mismatches':len(intended),'observations':{},
         'roundtrips':{},'source_only_requested':source_only,'passed':True}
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
    with tempfile.TemporaryDirectory(prefix='dur-ir6-') as tmp:
        base=Path(tmp); wd=base/'dur'; wd.mkdir()
        (wd/'input.dur').write_bytes(source('dur',mutant).encode('ascii'))
        t.run([binary,'ir','input.dur','--out','fixture.durir'],wd)
        wire=(wd/'fixture.durir').read_bytes()
        if wire.splitlines()[0]!=b'DURIR 6 i64-checked': raise ValueError('not canonical IR6')
        def vm_values(directory):
            return [ir5.vm(binary,directory,n,a) for n,a,_ in rows]
        compare('dur_vm',vm_values(wd))
        for target,values in ir4.execute_exports(binary,wd,rows,cc,rustc):
            compare('dur_'+target,values,True)
        compare('llvm_host',llvm_results(binary,wd,rows,cc,llvm_bin),True)
        # Re-lower each recovered/imported version separately; only source spans
        # are ignored by structural_ir. Execute wrappers from each re-lowering.
        for mode,lang,ext in [('recover',None,None),('canonical-c','c','c'),('canonical-rust','rust','rs')]:
            route=base/mode; route.mkdir()
            if mode=='recover':
                t.run([binary,'recover',wd/'fixture.durir','--out','restored.dur'],route)
            else:
                t.run([binary,'import',wd/('generated.'+ext),'--from',lang,'--ir',wd/'fixture.durir','--out','restored.dur'],route)
            restored=t.run([binary,'ir','restored.dur'],route)
            (route/'fixture.durir').write_bytes(restored)
            equal=tr.structural_ir(wire)==tr.structural_ir(restored)
            out['roundtrips'][mode]=equal; out['passed'] &= equal
            compare(mode+'_vm',vm_values(route))
        if source_only:
            for lang,ext in [('c','c'),('rust','rs')]:
                route=base/('source-'+lang); route.mkdir()
                src='input.'+ext; (route/src).write_bytes(source(lang,mutant).encode('ascii'))
                t.run([binary,'import-source',src,'--from',lang,'--out','restored.dur'],route)
                t.run([binary,'ir','restored.dur','--out','fixture.durir'],route)
                if (route/'fixture.durir').read_bytes().splitlines()[0]!=b'DURIR 6 i64-checked':
                    raise ValueError('not canonical source-only IR6')
                compare('source-'+lang+'_vm',vm_values(route))
    if python_source_only:
        import trinity_python_source
        out['python_source_lane']=trinity_python_source.suite(binary,cc,rustc,llvm_bin,mutant)
        out['passed'] &= out['python_source_lane']['passed']
    if mutant and not intended: out['passed']=False
    return out


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--dur',type=Path,required=True)
    p.add_argument('--cc',default='cc');p.add_argument('--rustc',default='rustc')
    p.add_argument('--llvm-bin',type=Path);p.add_argument('--negative-control',action='store_true')
    p.add_argument('--source-only',action='store_true',help='also require metadata-free bitwise C/Rust import')
    p.add_argument('--python-source-only',action='store_true',help='also require independent actual Python source/import comparison')
    p.add_argument('--report',type=Path)
    a=p.parse_args()
    try:
        report=suite(a.dur.resolve(strict=True),a.cc,a.rustc,a.llvm_bin,a.negative_control,a.source_only,a.python_source_only)
    except (ValueError,OSError,subprocess.SubprocessError,KeyError) as e:
        report={'passed':False,'error':str(e)}
    text=json.dumps(report,indent=2,sort_keys=True)+'\n'
    if a.report: a.report.write_text(text,encoding='utf-8')
    print(text,end='')
    return 0 if report['passed'] else 1


if __name__=='__main__': sys.exit(main())
