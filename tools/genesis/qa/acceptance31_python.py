#!/usr/bin/env python3
"""Independent finite CPython known-locals checked arithmetic witness qualification."""
from __future__ import annotations
import argparse
import collections
import itertools
import json
from pathlib import Path
import tempfile
import sys
import acceptance29 as a
import acceptance29_locals as l


def calc(op,x,y):
    # Python floor division and remainder differ from DUR truncation and
    # numerator-sign remainder on mixed-sign nonexact inputs. Both remain
    # refused in the exact portable signed profile, including MIN/-1.
    if op in ('/','%'):
        q=a.quotient(x,y);r=x-q*y
        if r and (x<0)!=(y<0):raise a.Trap('floor/trunc semantic mismatch')
        return q if op=='/' else r
    return l.calc(op,x,y)

def corpus():
    good=[];bad=[]
    for op in ('+','-','*','/','%','<<','>>'):
        domains=(l.EDGES,l.EDGES) if op not in ('<<','>>') else (l.EDGES,l.COUNTS+(-1,64,a.MAX))
        for x,y in itertools.product(*domains):
            try:value=calc(op,x,y)
            except a.Trap as exc:bad.append((x,y,op,str(exc)));continue
            alt={'/':'%','<<':'>>','+':'-'}.get(op,op)
            try:mut=calc(alt,x,y)
            except a.Trap:alt=op;mut=value
            good.append(l.LocalCase('f'+str(len(good)),x,y,op,value,alt,mut))
    return good,bad

HEAD=''
TAIL='def main() -> int:\n    return 0\n'
def source(rows,mutation=False):
    funcs=[]
    for r in rows:
        op=r.mutant_op if mutation else r.op
        if op=='/':op='//'
        funcs.append(f'def {r.name}() -> int:\n    x: int = {r.x}\n    y: int = {r.y}\n    z: int = x {op} y\n    return z\n')
    return ''.join(funcs)+TAIL

CHAIN='''def mixed() -> int:
    x: int = -7
    y: int = -3
    q: int = x // y
    r: int = x % y
    return q + r
def mixed_exact() -> int:
    x: int = -8
    y: int = 4
    q: int = x // y
    r: int = x % y
    return q + r
def maxsafe() -> int:
    x: int = 9223372036854775807
    y: int = 1
    z: int = x - y
    return z + y
def minsafe() -> int:
    x: int = -9223372036854775808
    y: int = 1
    z: int = x + y
    return z - y
def chained() -> int:
    x: int = 5
    y: int = 3
    z: int = x & y
    return z << y
def priority() -> int:
    x: int = 1
    y: int = 2
    return x + y << y
def negative_shift() -> int:
    x: int = -1
    y: int = 63
    return (x << y) >> y
def unary_known() -> int:
    x: int = -7
    y: int = -x
    return y
def literal_floor() -> int:
    return (-7 // -3) + (-7 % -3)
def literal_shift() -> int:
    return (-1 << 63) >> 63
def literal_mixed_exact() -> int:
    return (-8 // 4) + (-8 % 4)
def main() -> int:
    return mixed()
'''
CHAIN_ROWS=[a.Case('mixed',(),1),a.Case('mixed_exact',(),-2),a.Case('maxsafe',(),a.MAX),a.Case('minsafe',(),a.MIN),a.Case('chained',(),8),a.Case('priority',(),12),a.Case('negative_shift',(),-1),a.Case('unary_known',(),7),a.Case('literal_floor',(),1),a.Case('literal_shift',(),-1),a.Case('literal_mixed_exact',(),-2),a.Case('main',(),1)]
BAD=[
 'def f(a: int) -> int:\n    x: int = a\n    return x + 1',
 'def id(a: int) -> int:\n    return a\ndef f() -> int:\n    x: int = id(1)\n    return x + 1',
 'def f(a: int) -> int:\n    x: int = a\n    return x * 0',
 'def f(a: int) -> int:\n    x: int = 2\n    return x << a',
 'def f() -> int:\n    x: int = 1\n    y: int = 2\n    return x // (y-y)',
 'def f() -> int:\n    x: int = 9223372036854775807\n    y: int = x+1\n    return y-1',
 'def f() -> int:\n    x: int = -9223372036854775808\n    y: int = -1\n    return x%y',
 'def f() -> int:\n    x: int = 1\n    x = 2\n    return x',
 'def f() -> int:\n    x = 2\n    return x+1',
 'def f() -> int:\n    x: int = 1\n    x: int = 2\n    return x',
 'def f() -> int:\n    x: int = 1\n    if True:\n        return x\n    else:\n        return x//0',
 'def f() -> int:\n    x: int = 1\n    return x/1',
 'def f() -> int:\n    x: int = 1\n    return x**1',
 'def f() -> int:\n    return -7//3',
 'def f() -> int:\n    return 7%-3',
 'def f() -> int:\n    return 1<<63',
 'def f() -> int:\n    return 1>>64',
 'def f() -> int:\n    x: int = -9223372036854775808\n    return -x',
 'def f() -> int:\n    x: int = 1\n    return +x',
]

def native_python(root,text,rows):
    # Trusted generated fixtures only. No imports/effects in original;
    # appended driver invokes each function once. Use isolated interpreter.
    path=root/'native-original.py'
    path.write_text(text+'\n'+''.join(f'print({r.name}())\n' for r in rows),encoding='ascii')
    lines=a.invoke([sys.executable,'-I',path],root).decode('ascii').splitlines()
    if len(lines)!=len(rows):raise ValueError('native output count differs')
    values=[int(x) for x in lines]
    if any(str(i)!=x or not a.MIN<=i<=a.MAX for i,x in zip(values,lines)):raise ValueError('invalid native scalar')
    return values

def qualify(binary,reference,cc,rustc,go,skip_reexports=False,reference_supports_known_python=False,candidate_supports_mutable_python=False,reference_supports_mutable_python=False):
    binary=binary.resolve(strict=True);reference=reference.resolve(strict=True)
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]));import trinity_ir8 as tr
    rows,bad=corpus();subset=l.representative(rows);counts=collections.Counter();observations={}
    def check(ok,k,d):
        if not ok:raise AssertionError((k,d))
        counts[k]+=1
    def compare(route,name,vals,selected,mutation):
        orig=[r.result for r in selected];want=[r.mutant_result if mutation else r.result for r in selected]
        desired={i for i,(x,y) in enumerate(zip(orig,want)) if not a.same(x,y)}
        diff={i for i,(x,y) in enumerate(zip(orig,vals)) if not a.same(x,y)}
        wrong={i for i,(x,y) in enumerate(zip(want,vals)) if not a.same(x,y)}
        check(len(vals)==len(selected) and diff==desired and not wrong,'equivalence',(name,sorted(wrong)[:10],sorted(diff^desired)[:10]))
        prev=route.get(name,{'tested':0,'mismatches':0,'expected_mismatches':0,'unexpected':[]})
        route[name]={'tested':prev['tested']+len(vals),'mismatches':prev['mismatches']+len(diff),'expected_mismatches':prev['expected_mismatches']+len(desired),'unexpected':[]}
    with tempfile.TemporaryDirectory(prefix='dur-ir8-known-python-') as td:
        root=Path(td)
        def typed(*args,exe=binary,reject=False):return a.invoke([exe,'typed',*args],root,reject=reject)
        p=root/'chain.py';p.write_text(CHAIN,encoding='ascii')
        if reference_supports_known_python:
            imported=typed('import-source',p,'--from','python')
            check(imported==typed('import-source',p,'--from','python',exe=reference),'prior-local-source-bytes','python')
            prior=root/'prior-python.dur';prior.write_bytes(imported)
            check(typed('ir',prior)==typed('ir',prior,exe=reference),'prior-local-ir-bytes','python')
        else:typed('import-source',p,'--from','python',exe=reference,reject=True);check(True,'baseline','prior known Python refusal')
        wd=root/'chain';wd.mkdir();d=wd/'source.dur';d.write_bytes(typed('import-source',p,'--from','python'));ir=wd/'source.durir';ir.write_bytes(typed('ir',d));rest=wd/'restored.dur';typed('recover',ir,'--out',rest)
        check(a.structural(typed('ir',rest))==a.structural(ir.read_bytes()),'chain-recovery','exact IR')
        vals=native_python(wd,CHAIN,CHAIN_ROWS)
        for i,r in enumerate(CHAIN_ROWS):
            check(a.same(vals[i],r.result),'chain-native',r)
            for path in (d,ir,rest):check(a.same(a.value(a.vm(binary,path,r)),r.result),'chain-vm',r)
        for mutation in (False,True):
            route={}
            for i,batch in enumerate(l.batches(rows)):
                wd=root/f'case-{int(mutation)}-{i}';wd.mkdir();text=source(batch,mutation);foreign=wd/'original.py';foreign.write_text(text,encoding='ascii')
                d=wd/'source.dur';d.write_bytes(typed('import-source',foreign,'--from','python'));ir=wd/'source.durir';ir.write_bytes(typed('ir',d));rest=wd/'restored.dur';typed('recover',ir,'--out',rest)
                check(a.structural(typed('ir',rest))==a.structural(ir.read_bytes()),'recovery','exact IR8 structure')
                funcs=l.ir_functions(ir.read_bytes());nrows=[a.Case(r.name,(),r.result) for r in batch]
                for r in batch:
                    ops=funcs[r.name];opcode=l.OP[r.mutant_op if mutation else r.op]
                    check(all(x in ops for x in ('bind 0','bind 1','bind 2','local 0','local 1','local 2',opcode)),'retained-bind',(r.name,ops))
                native=native_python(wd,text,nrows+[a.Case('main',(),0)])
                check(native[-1]==0,'native-main','scratch driver main value')
                compare(route,'native_original_python',native[:-1],batch,mutation)
                for path,name in [(d,'vm_source'),(ir,'vm_ir'),(rest,'vm_recovered')]:
                    compare(route,name,[a.value(a.vm(binary,path,r)) for r in nrows],batch,mutation)
            if not skip_reexports:
                wd=root/f'reexport-{int(mutation)}';wd.mkdir();f=wd/'original.py';f.write_text(source(subset,mutation));d=wd/'source.dur';d.write_bytes(typed('import-source',f,'--from','python'));ir=wd/'source.durir';ir.write_bytes(typed('ir',d))
                nrows=[a.Case(r.name,(),r.result) for r in subset];old=tr.BOOL_FNS;tr.BOOL_FNS=set()
                try:
                    for target in ('c','rust','python','go'):compare(route,'native_reexport_'+target,tr.native_results(binary,ir,nrows,target,cc,rustc,go),subset,mutation)
                finally:tr.BOOL_FNS=old
            observations['mutant' if mutation else 'positive']=route
        badfile=root/'bad.py';dest=root/'bad-output.dur'
        for x,y,op,kind in bad:
            row=l.LocalCase('f',x,y,op,0,op,0);text=source([row]);badfile.write_text(text);typed('import-source',badfile,'--from','python','--out',dest,reject=True);check(not dest.exists() and badfile.read_text()==text,'arithmetic-refusal',(x,y,op,kind))
        for body in BAD:
            text=HEAD+body+'\n'+TAIL;badfile.write_text(text)
            if candidate_supports_mutable_python and body=='def f() -> int:\n    x: int = 1\n    x = 2\n    return x':
                wd=root/'mutable-admitted';wd.mkdir();current=typed('import-source',badfile,'--from','python');d=wd/'source.dur';d.write_bytes(current);ir=wd/'wire.durir';ir.write_bytes(typed('ir',d));rest=wd/'restored.dur';typed('recover',ir,'--out',rest)
                check(typed('ir',ir)==ir.read_bytes() and a.structural(typed('ir',rest))==a.structural(ir.read_bytes()),'mutable-python-wire','canonical and recovered')
                if reference_supports_mutable_python:
                    check(typed('import-source',badfile,'--from','python',exe=reference)==current and typed('ir',d,exe=reference)==ir.read_bytes(),'mutable-python-prior','exact prior source/wire')
                else:typed('import-source',badfile,'--from','python',exe=reference,reject=True);check(True,'mutable-python-prior','prior refusal')
                row=a.Case('f',(),2)
                check(native_python(wd,text,[row])==[2],'mutable-python-native','actual original Python')
                for path in (d,ir,rest):check(a.value(a.vm(binary,path,row))==2,'mutable-python-vm',path.name)
            else:typed('import-source',badfile,'--from','python','--out',dest,reject=True);check(not dest.exists() and badfile.read_text()==text,'unknown-refusal',body)
    return {'binary_sha256':a.sha(binary.read_bytes()),'reference_sha256':a.sha(reference.read_bytes()),'counts':dict(counts),'vectors':len(rows),'reexport_vectors':len(subset),'observations':observations,'proof':False}

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--dur',type=Path,required=True);p.add_argument('--reference',type=Path,required=True);p.add_argument('--cc',default='cc');p.add_argument('--rustc',default='rustc');p.add_argument('--go',required=True);p.add_argument('--skip-reexports',action='store_true');p.add_argument('--reference-supports-known-python',action='store_true');p.add_argument('--candidate-supports-mutable-python',action='store_true');p.add_argument('--reference-supports-mutable-python',action='store_true');p.add_argument('--report',type=Path)
    args=p.parse_args();result=qualify(args.dur,args.reference,args.cc,args.rustc,args.go,args.skip_reexports,args.reference_supports_known_python,args.candidate_supports_mutable_python,args.reference_supports_mutable_python);text=json.dumps(result,sort_keys=True,indent=2)+'\n'
    if args.report:
        with args.report.open('x') as file:file.write(text)
    print(text,end='')
