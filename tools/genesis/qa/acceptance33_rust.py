#!/usr/bin/env python3
"""Independent Rust source-only fixed array witness differential, not a proof."""
from __future__ import annotations
import argparse
import collections
import itertools
import json
from pathlib import Path
import tempfile
import sys
import acceptance31 as a

SOURCE='''fn identity(x:i64)->i64{x}
fn first(a:i64,b:i64,c:bool)->i64{
    let t:[i64;2]=[a,b];
    let flag:[bool;1]=[c];
    if flag[0] {t[0]} else {t[0]}
}
fn choose(a:i64,b:i64,c:bool)->i64{
    let t:[i64;2]=[a,b];
    let flag:[bool;1]=[c];
    if flag[0] {t[0]} else {t[1]}
}
fn chain(a:i64,b:i64,c:bool)->i64{
    let t:[i64;2]=[identity(a),b];
    let flag:[bool;1]=[c];
    let u:[i64;2]=[t[0]^t[1],t[1]];
    let more:[bool;1]=[!flag[0]];
    if more[0] {u[0]} else {t[0]}
}
fn callfirst(a:i64,b:i64,c:bool)->i64{
    let t:[i64;2]=[a,b];
    let flag:[bool;1]=[c];
    first(t[0],t[1],flag[0])
}
fn deep(a:i64,b:i64,c:bool,d:bool)->i64{
    let t:[i64;2]=[a,b];
    let flags:[bool;2]=[c,d];
    if flags[0] && flags[1] {t[0]} else {t[1]}
}
fn logic(a:bool,b:bool,c:bool)->bool{
    let t:[bool;3]=[a,b,c];
    (t[0] && t[1]) || t[2]
}
fn known()->i64{
    let t:[i64;2]=[-7i64,-3i64];
    let v:[i64;2]=[t[0]/t[1],t[0]%t[1]];
    let flag:[bool;1]=[true];
    if flag[0] {(v[0]<<2i64)+v[1]} else {0i64}
}
fn singleton(a:i64)->i64{
    let t:[i64;1]=[a,];
    t[0]
}
fn main()->i64{first(42i64,17i64,true)}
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
    old='fn first(a:i64,b:i64,c:bool)->i64{\n    let t:[i64;2]=[a,b];'
    new='fn first(a:i64,b:i64,c:bool)->i64{\n    let t:[i64;2]=[b,a];'
    if source.count(old)!=1:raise ValueError('mutation marker mismatch')
    return source.replace(old,new,1)
def native(root,source,rows,rustc,checks='yes'):
    marker='fn main()->i64'
    if source.count(marker)!=1:raise ValueError('unexpected hosted fragment')
    driver=source.replace(marker,'fn foreignentry()->i64',1)+'\nfn main(){\n'
    for r in rows:
        name='foreignentry' if r.name=='main' else r.name
        args=','.join(str(x).lower() if type(x) is bool else ('i64::MIN' if x==a.MIN else f'{x}i64') for x in r.args)
        driver+=f'println!("{{}}",{name}({args}));\n'
    driver+='}\n';p=root/f'driver-{checks}.rs';p.write_text(driver,encoding='ascii')
    exe=root/f'native-{checks}'
    a.invoke([rustc,'--edition=2024','-C',f'overflow-checks={checks}',p,'-o',exe],root)
    lines=a.invoke([exe],root).decode('ascii').splitlines()
    if len(lines)!=len(rows):raise ValueError('native output count differs')
    return [(line=='true') if type(row.result) is bool and line in ('true','false') else int(line) for line,row in zip(lines,rows)]
BAD=[
 'let a:[i64;0]=[];0i64','let a:[i64;65]=[42i64];0i64','let a:[i64;01]=[42i64];0i64','let a:[i64;2]=[42i64];a[0]',
 'let a:[i64;1]=[42i64,43i64];a[0]','let a:[i64;2]=[42i64;2];a[0]','let a:[i64;1]=[true];0i64','let a:[bool;1]=[42i64];0i64',
 'let a:[i64;1]=[42i64];a[1]','let a:[i64;1]=[42i64];a[-1]','let a:[i64;1]=[42i64];a[true]','let a:[i64;1]=[42i64];a[0+0]',
 'let a:[i64;1]=[42i64];a[0usize]','let a:[i64;1]=[42i64];a[0..1]','let a:[i64;1]=[42i64];a[0][0]','let a:[i64;1]=[42i64];a',
 'let a:[i64;1]=[42i64];let b:[i64;1]=a;b[0]','let mut a:[i64;1]=[42i64];a[0]','let a:[i64;1]=[42i64];a[0]=0i64;a[0]',
 'let a:[i64;1]=[42i64];let a:[i64;1]=[0i64];a[0]','let a:[i64;1]=[9223372036854775807i64+1i64];0i64',
 'let a:[i64;1]=[1i64/0i64];0i64','let a:[i64;1]=[42i64];let i:i64=0i64;a[i]','let a:[[i64;1];1]=[[42i64]];a[0][0]',
 'let a:[i64;1]=[a[0]];a[0]','let a:[i64;1]=[42i64];if true {a[0]} else {let b:[i64;1]=[0i64];b[0]}',
 'let a:[i64;2]=[-9223372036854775808i64,-1i64];a[0]%a[1]','let a:[i64;2]=[1i64,63i64];a[0]<<a[1]',
]
BAD_FULL=[
 'fn f(x:[i64;1])->i64{x[0]} fn main()->i64{0i64}','fn f()->[i64;1]{[42i64]} fn main()->i64{0i64}',
 'fn f(x:i64)->i64{let a:[i64;1]=[x];a[0]+1i64} fn main()->i64{f(0i64)}','fn f()->i64{42i64} fn main()->i64{let a:[i64;1]=[f()];a[0]+1i64}',
]
def bound(n):
    val=','.join(f'{i}i64' for i in range(n));return f'fn main()->i64{{let a:[i64;{n}]=[{val}];a[{n-1}]}}'
def qualify(binary,reference,cc,rustc,go,skip_reexports=False,reference_supports_arrays=False):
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
    with tempfile.TemporaryDirectory(prefix='dur-ir8-rust-array-') as td:
        root=Path(td)
        def typed(*args,exe=binary,reject=False):return a.invoke([exe,'typed',*args],root,reject=reject)
        p=root/'baseline.rs';p.write_text(SOURCE,encoding='ascii')
        if reference_supports_arrays:
            imported=typed('import-source',p,'--from','rust')
            check(imported==typed('import-source',p,'--from','rust',exe=reference),'prior-array-source','exact previous source')
            src=root/'prior-array.dur';src.write_bytes(imported)
            for args in [('ir',src),('run',src),*[('convert',src,'--to',x) for x in ('c','rust','python','go')]]:
                check(typed(*args)==typed(*args,exe=reference),'prior-array-artifact',args[0])
        else:typed('import-source',p,'--from','rust',exe=reference,reject=True);check(True,'baseline','prior Rust arrays refused')
        import acceptance29_locals as prev
        p.write_text(prev.RUST_CHAIN,encoding='ascii')
        old=typed('import-source',p,'--from','rust',exe=reference)
        check(old==typed('import-source',p,'--from','rust'),'prior-source-bytes','known Rust locals')
        oldsrc=root/'previous.dur';oldsrc.write_bytes(old)
        for args in [('ir',oldsrc),('run',oldsrc),*[('convert',oldsrc,'--to',x) for x in ('c','rust','python','go')]]:
            check(typed(*args)==typed(*args,exe=reference),'prior-artifact-bytes',args[0])
        for mutation in (False,True):
            wd=root/('mutant' if mutation else 'positive');wd.mkdir();text=mutate(SOURCE) if mutation else SOURCE
            foreign=wd/'original.rs';foreign.write_text(text,encoding='ascii')
            d=wd/'source.dur';d.write_bytes(typed('import-source',foreign,'--from','rust'));ir=wd/'source.durir';ir.write_bytes(typed('ir',d));rest=wd/'restored.dur';typed('recover',ir,'--out',rest)
            check(a.structural(typed('ir',rest))==a.structural(ir.read_bytes()),'recovery','exact IR8 structure')
            check(typed('ir',ir)==ir.read_bytes(),'canonical','byte exact')
            route={}
            compare(route,'native_original_rust_checked',native(wd,text,rows,rustc,'yes'),rows,mutation)
            compare(route,'native_original_rust_release_arithmetic',native(wd,text,rows,rustc,'no'),rows,mutation)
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
        badfile=root/'bad.rs';dest=root/'bad-output.dur'
        for text in ['fn main()->i64{'+b+'}' for b in BAD]+BAD_FULL+[bound(65)]:
            badfile.write_text(text,encoding='ascii');typed('import-source',badfile,'--from','rust','--out',dest,reject=True);check(not dest.exists() and badfile.read_text()==text,'refusal',text)
        text=bound(64);badfile.write_text(text);local=root/'bound64.dur';local.write_bytes(typed('import-source',badfile,'--from','rust'));check(native(root,text,[a.Case('main',(),63)],rustc)==[63] and a.value(a.vm(binary,local,a.Case('main',(),63)))==63,'bound','64 items')
    return {'binary_sha256':a.sha(binary.read_bytes()),'reference_sha256':a.sha(reference.read_bytes()),'counts':dict(counts),'vectors':len(rows),'reexport_vectors':len(subset),'observations':observations,'proof':False}
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--dur',type=Path,required=True);p.add_argument('--reference',type=Path,required=True);p.add_argument('--cc',default='cc');p.add_argument('--rustc',default='rustc');p.add_argument('--go',required=True);p.add_argument('--skip-reexports',action='store_true');p.add_argument('--reference-supports-arrays',action='store_true');p.add_argument('--report',type=Path)
    args=p.parse_args();result=qualify(args.dur,args.reference,args.cc,args.rustc,args.go,args.skip_reexports,args.reference_supports_arrays);text=json.dumps(result,sort_keys=True,indent=2)+'\n'
    if args.report:
        with args.report.open('x') as file:file.write(text)
    print(text,end='')
