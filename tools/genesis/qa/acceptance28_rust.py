#!/usr/bin/env python3
"""Independent static checked Rust / % << >> native and VM differential."""
import argparse
import collections
import json
from pathlib import Path
import re
import sys
import tempfile
import acceptance28 as a


def rust_expr(s):
    return re.sub(r'(?<![A-Za-z0-9])([0-9]+)(?![A-Za-z0-9])',r'\1i64',s)


def corpus():
    safe,bad=a.static_corpus();rows=[]
    for r in safe:
        if r.op=='precedence':continue
        rows.append(a.StaticCase(r.name,rust_expr(r.expr),r.result,rust_expr(r.mutant_expr),r.mutant_result,r.op))
    extra=[('2i64 * 3i64 << 1i64',12),('1i64 + 2i64 << 3i64',24),('64i64 >> 1i64 * 2i64',16),
           ('-7i64 / 3i64 % 2i64',0),('(-7i64 % 3i64) << 1i64',-2),('(-7i64 >> 1i64) & 3i64',0),
           ('(2i64+3i64)<<1i64',10),('!(-1i64)<<63i64',0),('1i64<<2i64+3i64',32),
           ('(-9223372036854775808i64)>>63i64',-1),('(-1i64)<<63i64',a.MIN),
           ('(9223372036854775807i64/2i64)<<1i64',a.MAX-1)]
    for i,(expr,v) in enumerate(extra):rows.append(a.StaticCase('prec'+str(i),expr,v,expr,v,'precedence'))
    return rows,[(rust_expr(expr),kind) for expr,kind in bad]


def source(rows,mutant=False):
    return ''.join(f'fn {r.name}()->i64{{{r.mutant_expr if mutant else r.expr}}}\n' for r in rows)+'fn main()->i64{0i64}\n'


BAD_DYNAMIC=[
 'fn f(a:i64)->i64{a/1i64}','fn f(a:i64)->i64{1i64/a}',
 'fn f(a:i64)->i64{a%1i64}','fn f(a:i64)->i64{1i64%a}',
 'fn f(a:i64)->i64{a<<0i64}','fn f(a:i64)->i64{1i64<<a}',
 'fn f(a:i64)->i64{a>>0i64}','fn f(a:i64)->i64{1i64>>a}',
 'fn f(a:i64)->i64{let x:i64=2i64;x/1i64}',
 'fn id(a:i64)->i64{a} fn f(a:i64)->i64{id(a)<<1i64}',
 'fn f(a:i64)->bool{false&&(1i64/0i64==0i64)}',
 'fn f(a:i64)->i64{if true {0i64}else{1i64<<64i64}}',
 'fn f(a:i64)->i64{0i64*(9223372036854775807i64<<1i64)}',
 'fn f(a:i64)->i64{((-9223372036854775808i64)/(-1i64))%1i64}',
 'fn f(a:i64)->i64{(1i64<<64i64)&0i64}',
]


def qualify(binary,reference,cc,rustc,go,skip_reexports=False,reference_supports_static_rust=False,candidate_supports_known_rust_locals=False,reference_supports_known_rust_locals=False):
    binary=binary.resolve(strict=True);reference=reference.resolve(strict=True)
    import acceptance22 as oldqa
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]));import trinity_ir8 as tr
    rows,bad=corpus();counts=collections.Counter();observations={}
    def check(ok,k,d):
        if not ok:raise AssertionError((k,d))
        counts[k]+=1
    def compare(route,name,vals,selected,mutation):
        orig=[r.result for r in selected];want=[r.mutant_result if mutation else r.result for r in selected]
        desired={i for i,(x,y) in enumerate(zip(orig,want)) if not a.same(x,y)}
        diff={i for i,(x,y) in enumerate(zip(orig,vals)) if not a.same(x,y)}
        wrong={i for i,(x,y) in enumerate(zip(want,vals)) if not a.same(x,y)}
        check(len(vals)==len(selected) and diff==desired and not wrong,'equivalence',(name,sorted(wrong)[:10],sorted(diff^desired)[:10]))
        prior=route.get(name,{'tested':0,'mismatches':0,'expected_mismatches':0,'unexpected':[]})
        route[name]={'tested':prior['tested']+len(vals),'mismatches':prior['mismatches']+len(diff),'expected_mismatches':prior['expected_mismatches']+len(desired),'unexpected':[]}
    with tempfile.TemporaryDirectory(prefix='dur-ir8-static-rust-') as td:
        root=Path(td)
        def typed(*args,exe=binary,reject=False):return a.invoke([exe,'typed',*args],root,reject=reject)
        baseline=root/'baseline.rs';baseline.write_text('fn main()->i64{6i64/2i64}')
        if reference_supports_static_rust:
            previous=typed('import-source',baseline,'--from','rust',exe=reference);check(previous==typed('import-source',baseline,'--from','rust'),'baseline','previous static Rust source exact')
            prior=root/'previous-static.dur';prior.write_bytes(previous)
            for args in [('ir',prior),('run',prior),*[('convert',prior,'--to',x) for x in ('c','rust','python','go')]]:
                check(typed(*args)==typed(*args,exe=reference),'baseline','previous static Rust exact '+args[0])
        else:
            typed('import-source',baseline,'--from','rust',exe=reference,reject=True);check(True,'baseline','prior static Rust refusal')
        for mutation in (False,True):
            route={}
            for i,batch in enumerate(a.chunks(rows)):
                wd=root/f'case-{int(mutation)}-{i}';wd.mkdir();foreign=wd/'original.rs';text=source(batch,mutation);foreign.write_text(text,encoding='ascii')
                imported=wd/'source.dur';imported.write_bytes(typed('import-source',foreign,'--from','rust'))
                if reference_supports_static_rust:
                    check(imported.read_bytes()==typed('import-source',foreign,'--from','rust',exe=reference),'previous-static-rust','batch import exact')
                    for args in [('ir',imported),('run',imported),*[('convert',imported,'--to',x) for x in ('c','rust','python','go')]]:
                        check(typed(*args)==typed(*args,exe=reference),'previous-static-rust','batch '+args[0]+' exact')
                ir=wd/'source.durir';ir.write_bytes(typed('ir',imported));restored=wd/'restored.dur';typed('recover',ir,'--out',restored)
                check(a.structural(typed('ir',restored))==a.structural(ir.read_bytes()),'recovery','exact IR8 structure')
                nrows=[(r.name,(),r.result) for r in batch]+[('main',(),0)]
                native=oldqa.native_observations(wd,text,'rust',nrows,cc,rustc);check(native[-1]==0,'native','hosted main driver value')
                compare(route,'native_original_rust',native[:-1],batch,mutation)
                for path,name in [(imported,'vm_source'),(ir,'vm_ir'),(restored,'vm_recovered')]:
                    compare(route,name,[a.vm(binary,path,a.Case(r.name,(),r.result)) for r in batch],batch,mutation)
            if not skip_reexports:
                selected=[]
                for op in dict.fromkeys(r.op for r in rows):
                    group=[r for r in rows if r.op==op];indices={0,len(group)//2,len(group)-1}
                    changed=[i for i,r in enumerate(group) if r.result!=r.mutant_result]
                    if changed:indices.update((changed[0],changed[-1]))
                    selected.extend(group[i] for i in sorted(indices))
                wd=root/f'reexport-{int(mutation)}';wd.mkdir();foreign=wd/'source.rs';foreign.write_text(source(selected,mutation));d=wd/'source.dur';d.write_bytes(typed('import-source',foreign,'--from','rust'));ir=wd/'source.durir';ir.write_bytes(typed('ir',d))
                js=[a.Case(r.name,(),r.result) for r in selected];old=tr.BOOL_FNS;tr.BOOL_FNS=set()
                try:
                    for target in ['c','rust','python']+(['go'] if go else []):compare(route,'native_reexport_'+target,tr.native_results(binary,ir,js,target,cc,rustc,go),selected,mutation)
                finally:tr.BOOL_FNS=old
            observations['mutant' if mutation else 'positive']=route
        badfile=root/'bad.rs';dest=root/'bad.dur'
        for expr,kind in bad:
            badfile.write_text(f'fn main()->i64{{{expr}}}');typed('import-source',badfile,'--from','rust','--out',dest,reject=True);check(not dest.exists(),'static-refusal',(expr,kind))
        admitted_local='fn f(a:i64)->i64{let x:i64=2i64;x/1i64}'
        for body in BAD_DYNAMIC:
            text=body+'\nfn main()->i64{0i64}';badfile.write_text(text)
            if candidate_supports_known_rust_locals and body==admitted_local:
                current=typed('import-source',badfile,'--from','rust')
                if reference_supports_known_rust_locals:
                    check(current==typed('import-source',badfile,'--from','rust',exe=reference),'known-rust-baseline','prior local import exact')
                else:
                    typed('import-source',badfile,'--from','rust',exe=reference,reject=True);check(True,'known-rust-baseline','prior local refusal')
                wd=root/'known-rust-admitted';wd.mkdir();d=wd/'source.dur';d.write_bytes(current);ir=wd/'source.durir';ir.write_bytes(typed('ir',d));rest=wd/'restored.dur';typed('recover',ir,'--out',rest)
                row=a.Case('f',(7,),2);native_source=wd/'native.rs';native_source.write_text('#![allow(unused_variables)]\n'+oldqa.native_source(text,'rust',[(row.name,row.args,row.result),('main',(),0)]));native_exe=wd/'native-run'
                a.invoke([rustc,'-C','overflow-checks=yes',native_source,'-o',native_exe],wd)
                check(a.invoke([native_exe],wd).decode().splitlines()==['2','0'] and all(a.vm(binary,p,row)==2 for p in (d,ir,rest)) and a.structural(typed('ir',rest))==a.structural(ir.read_bytes()),'known-rust-admitted','new native and three VM routes')
            else:
                typed('import-source',badfile,'--from','rust','--out',dest,reject=True);check(not dest.exists(),'dynamic-refusal',body)
    return {'binary_sha256':a.sha(binary.read_bytes()),'reference_sha256':a.sha(reference.read_bytes()),'counts':dict(counts),'vectors':len(rows),'observations':observations,'proof':False}

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--dur',type=Path,required=True);p.add_argument('--reference',type=Path,required=True);p.add_argument('--cc',default='cc');p.add_argument('--rustc',default='rustc');p.add_argument('--go');p.add_argument('--skip-reexports',action='store_true');p.add_argument('--reference-supports-static-rust',action='store_true',help='reference admits static Rust; compare exact bytes');p.add_argument('--candidate-supports-known-rust-locals',action='store_true');p.add_argument('--reference-supports-known-rust-locals',action='store_true');p.add_argument('--report',type=Path)
    args=p.parse_args();result=qualify(args.dur,args.reference,args.cc,args.rustc,args.go,args.skip_reexports,args.reference_supports_static_rust,args.candidate_supports_known_rust_locals,args.reference_supports_known_rust_locals);text=json.dumps(result,sort_keys=True,indent=2)+'\n'
    if args.report:
        with args.report.open('x') as file:file.write(text)
    print(text,end='')
