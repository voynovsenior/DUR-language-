#!/usr/bin/env python3
"""Independent finite IR5 checked signed division/remainder differential witnesses."""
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
import trinity_recovery as tr
import trinity_vm as tv
from llvm.build_object import build

EDGES = (t.MIN, t.MIN+1, -7, -3, -1, 0, 1, 3, 7, t.MAX-1, t.MAX)
FN = ('quotient', 'remainder', 'firstzero', 'firstoverflow', 'lazy', 'callrem')
SOURCES = {
    'quotient': '(x / y)',
    'remainder': '(x % y)',
    'firstzero': '((x / y) + (x + 1))',
    'firstoverflow': '((x + 1) + (x / y))',
    'callrem': '(remainder(x, y) + quotient(x, y))',
}
RUST = {
    'quotient': 'x.checked_div(y).unwrap()',
    'remainder': 'x.checked_rem(y).unwrap()',
    'firstzero': 'x.checked_div(y).unwrap().checked_add(x.checked_add(1i64).unwrap()).unwrap()',
    'firstoverflow': 'x.checked_add(1i64).unwrap().checked_add(x.checked_div(y).unwrap()).unwrap()',
    'callrem': 'remainder(x, y).checked_add(quotient(x, y)).unwrap()',
}


def qr(x, y):
    if y == 0:
        raise ZeroDivisionError
    if (x,y) == (t.MIN,-1):
        raise OverflowError
    q = abs(x) // abs(y)
    if (x < 0) != (y < 0):
        q = -q
    return q, x-q*y


def reference(name,x,y):
    if name == 'quotient':
        return qr(x,y)[0]
    if name == 'remainder':
        return qr(x,y)[1]
    if name == 'firstzero':
        return ir4.checked(qr(x,y)[0]+ir4.checked(x+1))
    if name == 'firstoverflow':
        return ir4.checked(ir4.checked(x+1)+qr(x,y)[0])
    if name == 'lazy':
        if y == 0:
            return 42
        if x == t.MIN and y == -1:
            return 73
        return qr(x,y)[1]
    if name == 'callrem':
        q,r=qr(x,y)
        return ir4.checked(r+q)
    raise ValueError(name)


def cases():
    rows=[]
    for name in FN:
        for x,y in itertools.product(EDGES,repeat=2):
            try:
                want={'value':str(reference(name,x,y))}
            except OverflowError:
                want={'trap':'i64_overflow'}
            except ZeroDivisionError:
                want={'trap':'division_by_zero'}
            rows.append((name,(x,y),want))
    return rows


# Mutate precisely the quotient function into floor division, even at signed
# extrema. q and r check trap conditions before any sign test. A nonzero
# remainder with opposite signs takes q-1 (representable for all valid inputs).
def source(lang, mutant):
    lines=['fn main() -> i64 { 0i64 }'] if lang=='rust' else [
        '#include <stdint.h>', 'int64_t main(void) { return 0; }'] if lang=='c' else [
        'int main() { return 0; }']
    for name in FN:
        if lang=='rust':
            sig=f'fn {name}(x: i64, y: i64) -> i64'
            body=RUST.get(name, 'if y == 0i64 { 42i64 } else { if x == (-9223372036854775807i64).checked_sub(1i64).unwrap() { if y == -1i64 { 73i64 } else { remainder(x,y) } } else { remainder(x,y) } }')
            if mutant and name=='quotient':
                body='let q: i64 = x.checked_div(y).unwrap(); let r: i64 = x.checked_rem(y).unwrap(); if r == 0i64 { q } else { if x < 0i64 { if y > 0i64 { q.checked_sub(1i64).unwrap() } else { q } } else { if y < 0i64 { q.checked_sub(1i64).unwrap() } else { q } } }'
        else:
            ty='int64_t' if lang=='c' else 'int'
            sig=('pure ' if lang=='dur' else '')+f'{ty} {name}({ty} x, {ty} y)'
            body='return '+SOURCES[name]+';' if name in SOURCES else 'if (y == 0) { return 42; } else { if (x == ((-9223372036854775807) - 1)) { if (y == -1) { return 73; } else { return remainder(x,y); } } else { return remainder(x,y); } }'
            if mutant and name=='quotient':
                body=f'{ty} q = x / y; {ty} r = x % y; if (r == 0) {{ return q; }} else {{ if (x < 0) {{ if (y > 0) {{ return q - 1; }} else {{ return q; }} }} else {{ if (y < 0) {{ return q - 1; }} else {{ return q; }} }} }}'
        lines.append(f'{sig} {{ {body} }}')
    return '\n'.join(lines)+'\n'


def vm(binary,wd,name,args):
    raw=tv.observe(binary,wd,name,args)
    if raw.get('outcome')=='trapped' and raw.get('trap',{}).get('kind')=='division_by_zero':
        return {'trap':'division_by_zero'}
    return tv.normalize(raw)


def collapse(value):
    return {'trap':'i64_overflow'} if 'trap' in value else value


def llvm_results(binary,wd,rows,cc,llvm_bin):
    host={('Linux','x86_64'):'x86_64-linux',('Linux','aarch64'):'arm64-linux',
          ('Darwin','arm64'):'arm64-macos'}[(platform.system(),platform.machine())]
    build(binary,wd/'fixture.durir',host,wd/'probe.o',llvm_bin)
    t.run([cc,'-dynamiclib' if host=='arm64-macos' else '-shared','probe.o','-o','probe.so'],wd)
    lib=ctypes.CDLL(str(wd/'probe.so'))
    result=[]
    for name,args,_ in rows:
        fn=getattr(lib,'dur3_'+name)
        fn.argtypes=[ctypes.c_int64]*2+[ctypes.POINTER(ctypes.c_int64)]
        fn.restype=ctypes.c_int32
        sentinel=0x7efe123455aa7722
        out=ctypes.c_int64(sentinel)
        status=fn(*args,ctypes.byref(out))
        if status==0:
            result.append({'value':str(out.value)})
        elif status==1 and out.value==sentinel:
            result.append({'trap':'i64_overflow'})
        else:
            raise ValueError(f'bad LLVM ABI status/store: {status}, {out.value}')
    return result


def suite(binary,cc,rustc,llvm_bin,mutant):
    rows=cases()
    # Mutant only changes quotient and functions calling quotient.
    wrong=set()
    if mutant:
        for i,(name,(x,y),expected) in enumerate(rows):
            if name in ('quotient','callrem') and 'value' in expected and x*y<0 and x%y!=0:
                wrong.add(i)
    out={'binary_sha256':t.digest(binary.read_bytes()),'vectors':len(rows),
         'oracle_overflows':sum(e=={'trap':'i64_overflow'} for _,_,e in rows),
         'oracle_zero_division':sum(e=={'trap':'division_by_zero'} for _,_,e in rows),
         'negative_control':mutant,'expected_mismatches':len(wrong),'observations':{},
         'roundtrips':{},'passed':True}
    def compare(key,values,collapsed=False):
        expected=[collapse(e) if collapsed else e for _,_,e in rows]
        errors={i for i,(a,b) in enumerate(zip(values,expected)) if a!=b}
        passed=len(values)==len(rows) and errors==wrong
        out['observations'][key]={'tested':len(values),'mismatches':len(errors),
                                  'unexpected_indices':sorted(errors^wrong)[:10],'passed':passed}
        out['passed'] &= passed
    with tempfile.TemporaryDirectory(prefix='dur-ir5-') as tmp:
        base=Path(tmp)
        for lang,ext in [('dur','dur'),('c','c'),('rust','rs')]:
            wd=base/lang; wd.mkdir()
            src='input.'+ext
            (wd/src).write_text(source(lang,mutant),encoding='ascii')
            if lang!='dur':
                t.run([binary,'import-source',src,'--from',lang,'--out','imported.dur'],wd)
                src='imported.dur'
            t.run([binary,'ir',src,'--out','fixture.durir'],wd)
            wire=(wd/'fixture.durir').read_bytes()
            if wire.splitlines()[0]!=b'DURIR 5 i64-checked':
                raise ValueError('not canonical IR5')
            def values():
                return [vm(binary,wd,n,a) for n,a,_ in rows]
            compare(lang+'_vm',values())
            if lang=='dur':
                for target,result in ir4.execute_exports(binary,wd,rows,cc,rustc):
                    compare(lang+'_'+target,result,True)
                compare('llvm_host',llvm_results(binary,wd,rows,cc,llvm_bin),True)
            t.run([binary,'recover','fixture.durir','--out','recovered.dur'],wd)
            t.run([binary,'ir','recovered.dur','--out','recovered.durir'],wd)
            restored=(wd/'recovered.durir').read_bytes()
            equal=tr.structural_ir(wire)==tr.structural_ir(restored)
            out['roundtrips'][lang]=equal; out['passed'] &= equal
            if lang=='dur':
                (wd/'fixture.durir').write_bytes(restored)
                compare('recovered_vm',values())
    return out


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--dur',type=Path,required=True)
    p.add_argument('--cc',default='cc'); p.add_argument('--rustc',default='rustc')
    p.add_argument('--llvm-bin',type=Path)
    p.add_argument('--negative-control',action='store_true');p.add_argument('--report',type=Path)
    a=p.parse_args()
    try:
        report=suite(a.dur.resolve(),a.cc,a.rustc,a.llvm_bin,a.negative_control)
    except (ValueError,OSError,subprocess.SubprocessError,KeyError) as e:
        report={'passed':False,'error':str(e)}
    text=json.dumps(report,indent=2,sort_keys=True)+'\n'
    if a.report: a.report.write_text(text)
    print(text,end='')
    return 0 if report['passed'] else 1


if __name__=='__main__':
    sys.exit(main())
