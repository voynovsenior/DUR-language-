#!/usr/bin/env python3
"""Independent CPython source-only tuple witness differential, not a proof."""
from __future__ import annotations
import argparse
import collections
import itertools
import json
from pathlib import Path
import tempfile
import sys
import acceptance31 as a

SOURCE='''def identity(x: int) -> int:
    return x
def first(a: int,b: int,c: bool) -> int:
    t: tuple[tuple[int,int],bool] = ((a,b),c)
    return t[0][0]
def choose(a: int,b: int,c: bool) -> int:
    t: tuple[tuple[int,bool],int] = ((a,c),b)
    if t[0][1]:
        return t[0][0]
    else:
        return t[1]
def chain(a: int,b: int,c: bool) -> int:
    t: tuple[tuple[int,bool],int] = ((identity(a),c),b)
    u: tuple[int,tuple[bool,int]] = (t[0][0]^t[1],(not t[0][1],t[1]))
    if u[1][0]:
        return u[0]
    else:
        return t[0][0]
def callfirst(a: int,b: int,c: bool) -> int:
    t: tuple[int,tuple[int,bool]] = (a,(b,c))
    return first(t[0],t[1][0],t[1][1])
def deep(a: int,b: int,c: bool,d: bool) -> int:
    t: tuple[tuple[tuple[int,bool],int],bool] = (((a,c),b),d)
    if t[0][0][1] and t[1]:
        return t[0][0][0]
    else:
        return t[0][1]
def logic(a: bool,b: bool,c: bool) -> bool:
    t: tuple[tuple[bool,bool],bool] = ((a,b),c)
    return (t[0][0] and t[0][1]) or t[1]
def known() -> int:
    t: tuple[tuple[int,int],bool] = ((-7,-3),True)
    q: int = t[0][0] // t[0][1]
    r: int = t[0][0] % t[0][1]
    if t[1]:
        return (q<<2)+r
    else:
        return 0
def singleton(a: int) -> int:
    t: tuple[tuple[int],bool] = ((a,),True)
    return t[0][0]
def main() -> int:
    return first(42,17,True)
'''
def oracle(name,args,mutation=False):
    if name=='identity' or name=='singleton':return args[0]
    if name in ('first','callfirst'):return args[1] if mutation else args[0]
    if name=='choose':x,y,c=args;return x if c else y
    if name=='chain':x,y,c=args;return x if c else x^y
    if name=='deep':x,y,c,d=args;return x if c and d else y
    if name=='logic':x,y,z=args;return (x and y) or z
    if name=='known':return 7
    if name=='main':return 17 if mutation else 42
    raise ValueError(name)
def cases():
    ed=a.EDGES;bo=a.BOOL
    domains={'identity':(ed,),'first':(ed,ed,bo),'choose':(ed,ed,bo),'chain':(ed,ed,bo),'callfirst':(ed,ed,bo),'deep':(ed,ed,bo,bo),'logic':(bo,bo,bo),'known':(),'singleton':(ed,), 'main':()}
    return [a.Case(n,args,oracle(n,args)) for n,ds in domains.items() for args in itertools.product(*ds)]
def representative(rows):
    out=[]
    for n in dict.fromkeys(r.name for r in rows):
        group=[r for r in rows if r.name==n];indices={0,len(group)//2,len(group)-1}
        changed=[i for i,r in enumerate(group) if not a.same(r.result,oracle(r.name,r.args,True))]
        if changed:indices.update((changed[0],changed[-1]))
        out.extend(group[i] for i in sorted(indices))
    return out
def mutate(source):
    old='tuple[tuple[int,int],bool] = ((a,b),c)';new='tuple[tuple[int,int],bool] = ((b,a),c)'
    if source.count(old)!=1:raise ValueError('mutation marker mismatch')
    return source.replace(old,new,1)
def native(root,source,rows):
    # Only self-authored trusted input is executed. Python annotations are
    # actual runtime syntax; assert exact type rather than bool==int.
    driver=source+'\n'
    for r in rows:
        driver+=f'v={r.name}({",".join(repr(x) for x in r.args)})\nassert type(v) is {"bool" if type(r.result) is bool else "int"}\nprint(v)\n'
    p=root/'driver.py';p.write_text(driver,encoding='ascii')
    lines=a.invoke([sys.executable,'-I',p],root).decode('ascii').splitlines()
    if len(lines)!=len(rows):raise ValueError('native output count differs')
    return [(line=='True') if type(row.result) is bool and line in ('True','False') else int(line) for line,row in zip(lines,rows)]

BAD=[
 '    t: tuple[int] = (42)\n    return t[0]',
 '    t: tuple[int] = (42,)\n    return t[-1]',
 '    t: tuple[int] = (42,)\n    return t[0:1]',
 '    t: tuple[int] = (42,)\n    return t[True]',
 '    t: tuple[int] = (42,)\n    return t[1]',
 '    t: tuple[int] = (42,)\n    return t[0+0]',
 '    t: tuple[int] = (42,)\n    i: int = 0\n    return t[i]',
 '    t: tuple[int] = (42,)\n    return t',
 '    t: tuple[int] = (42,)\n    return t[0][0]',
 '    t: tuple[int,bool] = (True,42)\n    return 42',
 '    t: tuple[int,bool] = (42,)\n    return 42',
 '    t: tuple[int] = (42,43,)\n    return 42',
 '    t: tuple[int] = (42,)\n    u: tuple[int] = t\n    return u[0]',
 '    t: tuple[int] = (42,)\n    t[0] = 7\n    return t[0]',
 '    t: tuple[int] = (42,)\n    t: tuple[int] = (7,)\n    return t[0]',
 '    t: tuple[int] = (42,)\n    u: tuple[tuple[int]] = (t,)\n    return u[0][0]',
 '    t: tuple[tuple[tuple[tuple[int]]]] = ((((42,),),),)\n    return 0',
 '    t: tuple[int,int,int,int,int,int,int,int,int] = (1,2,3,4,5,6,7,8,9)\n    return 0',
 '    t: tuple[int] = (9223372036854775807+1,)\n    return 42',
 '    t: tuple[int] = (-7 // 3,)\n    return 42',
 '    t: tuple[int] = [42]\n    return t[0]',
 '    t: tuple[] = ()\n    return 42',
 '    t: tuple[int,int] = (1,2)\n    return t[2]',
 '    t: tuple[int] = (1,)\n    return t[1<<0]',
]
BAD_FULL=[
 'def f(x: int) -> int:\n    t: tuple[int] = (x,)\n    return t[0]+1\ndef main() -> int:\n    return f(0)\n',
 'def f(x: tuple[int]) -> int:\n    return x[0]\ndef main() -> int:\n    return 42\n',
 'def f() -> tuple[int]:\n    return (42,)\ndef main() -> int:\n    return 42\n',
]
def bound(n):
    typ='tuple['+','.join(['tuple[int,int,int,int,int,int,int,int]']*4+(['int'] if n==33 else []))+']'
    val='('+','.join(['('+','.join(str(i*8+j) for j in range(8))+')' for i in range(4)]+(['99'] if n==33 else []))+')'
    return f'def main() -> int:\n    t: {typ} = {val}\n    return t[3][7]\n'

def qualify(binary,reference,cc,rustc,go,skip_reexports=False,reference_supports_tuples=False):
    binary=binary.resolve(strict=True);reference=reference.resolve(strict=True)
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]));import trinity_ir8 as tr
    rows=cases();subset=representative(rows);counts=collections.Counter();observations={}
    def check(ok,k,d):
        if not ok:raise AssertionError((k,d))
        counts[k]+=1
    def compare(route,name,vals,selected,mutation):
        orig=[r.result for r in selected];want=[oracle(r.name,r.args,mutation) for r in selected]
        desired={i for i,(x,y) in enumerate(zip(orig,want)) if not a.same(x,y)}
        diff={i for i,(x,y) in enumerate(zip(orig,vals)) if not a.same(x,y)}
        wrong={i for i,(x,y) in enumerate(zip(want,vals)) if not a.same(x,y)}
        check(len(vals)==len(selected) and diff==desired and not wrong,'equivalence',(name,sorted(wrong)[:10],sorted(diff^desired)[:10]))
        route[name]={'tested':len(vals),'mismatches':len(diff),'expected_mismatches':len(desired),'unexpected':[]}
    with tempfile.TemporaryDirectory(prefix='dur-ir8-python-tuple-') as td:
        root=Path(td)
        def typed(*args,exe=binary,reject=False):return a.invoke([exe,'typed',*args],root,reject=reject)
        p=root/'baseline.py';p.write_text(SOURCE,encoding='ascii')
        if reference_supports_tuples:
            imported=typed('import-source',p,'--from','python')
            check(imported==typed('import-source',p,'--from','python',exe=reference),'prior-tuple-source','exact previous source')
            src=root/'prior-tuple.dur';src.write_bytes(imported)
            for args in [('ir',src),('run',src),*[('convert',src,'--to',x) for x in ('c','rust','python','go')]]:
                check(typed(*args)==typed(*args,exe=reference),'prior-tuple-artifact',args[0])
        else:typed('import-source',p,'--from','python',exe=reference,reject=True);check(True,'baseline','prior tuples refused')
        import acceptance31_python as prev
        p.write_text(prev.CHAIN,encoding='ascii')
        old=typed('import-source',p,'--from','python',exe=reference)
        check(old==typed('import-source',p,'--from','python'),'prior-source-bytes','known locals')
        oldsrc=root/'previous.dur';oldsrc.write_bytes(old)
        for args in [('ir',oldsrc),('run',oldsrc),*[('convert',oldsrc,'--to',x) for x in ('c','rust','python','go')]]:
            check(typed(*args)==typed(*args,exe=reference),'prior-artifact-bytes',args[0])
        for mutation in (False,True):
            wd=root/('mutant' if mutation else 'positive');wd.mkdir();text=mutate(SOURCE) if mutation else SOURCE
            foreign=wd/'original.py';foreign.write_text(text,encoding='ascii')
            d=wd/'source.dur';d.write_bytes(typed('import-source',foreign,'--from','python'));ir=wd/'source.durir';ir.write_bytes(typed('ir',d));rest=wd/'restored.dur';typed('recover',ir,'--out',rest)
            check(a.structural(typed('ir',rest))==a.structural(ir.read_bytes()),'recovery','exact IR8 structure')
            check(typed('ir',ir)==ir.read_bytes(),'canonical','byte exact')
            route={}
            compare(route,'native_original_python',native(wd,text,rows),rows,mutation)
            values=[[],[],[]]
            for row in rows:
                reports=[a.vm(binary,path,row,trace=128) for path in (d,ir,rest)]
                check(reports[0]==reports[1],'wire-trace',row)
                for i,report in enumerate(reports):
                    values[i].append(a.value(report));check(a.trace_before(report)==a.trace_before(reports[0]) and report['fuel_used']==reports[0]['fuel_used'],'trace-fuel',row)
                check(not reports[0]['trace_truncated'],'trace-complete',row)
            for name,vals in zip(('vm_source','vm_ir','vm_recovered'),values):compare(route,name,vals,rows,mutation)
            if not skip_reexports:
                oldbool=tr.BOOL_FNS;tr.BOOL_FNS={'logic'}
                try:
                    for target in ('c','rust','python','go'):compare(route,'native_reexport_'+target,tr.native_results(binary,ir,subset,target,cc,rustc,go),subset,mutation)
                finally:tr.BOOL_FNS=oldbool
            observations[wd.name]=route
        badfile=root/'bad.py';dest=root/'bad-output.dur'
        for text in ['def main() -> int:\n'+b+'\n' for b in BAD]+BAD_FULL+[bound(33)]:
            badfile.write_text(text,encoding='ascii');typed('import-source',badfile,'--from','python','--out',dest,reject=True);check(not dest.exists() and badfile.read_text()==text,'refusal',text)
        text=bound(32);badfile.write_text(text);local=root/'bound32.dur';local.write_bytes(typed('import-source',badfile,'--from','python'));check(native(root,text,[a.Case('main',(),31)])==[31] and a.value(a.vm(binary,local,a.Case('main',(),31)))==31,'bound','32 leaves')
    return {'binary_sha256':a.sha(binary.read_bytes()),'reference_sha256':a.sha(reference.read_bytes()),'counts':dict(counts),'vectors':len(rows),'reexport_vectors':len(subset),'observations':observations,'proof':False}
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--dur',type=Path,required=True);p.add_argument('--reference',type=Path,required=True);p.add_argument('--cc',default='cc');p.add_argument('--rustc',default='rustc');p.add_argument('--go',required=True);p.add_argument('--skip-reexports',action='store_true');p.add_argument('--reference-supports-tuples',action='store_true');p.add_argument('--report',type=Path)
    args=p.parse_args();result=qualify(args.dur,args.reference,args.cc,args.rustc,args.go,args.skip_reexports,args.reference_supports_tuples);text=json.dumps(result,sort_keys=True,indent=2)+'\n'
    if args.report:
        with args.report.open('x') as file:file.write(text)
    print(text,end='')
