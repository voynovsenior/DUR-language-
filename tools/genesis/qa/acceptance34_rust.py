#!/usr/bin/env python3
"""Independent Rust explicit linear mutation known-witness differential."""
from __future__ import annotations
import argparse,collections,itertools,json,sys,tempfile
from pathlib import Path
from acceptance34 import checked_invoke
import acceptance32 as a
import acceptance29_locals as l

EDGES=l.EDGES;COUNTS=l.COUNTS+(-1,64,a.MAX)
OPS=('add','sub','mul','div','rem','and','or','xor','shl','shr')
SYMBOL=a.OPS

def calc(op,x,y):return a.compound(op,x,y)
def corpus():
    good=[];bad=[]
    for op in OPS:
        for x,y in itertools.product(EDGES,COUNTS if op in ('shl','shr') else EDGES):
            try:value=calc(op,x,y)
            except a.Trap as exc:bad.append((x,y,op,str(exc)));continue
            alt={'div':'rem','shl':'shr','add':'sub','and':'or','xor':'and'}.get(op,op)
            try:mut=calc(alt,x,y)
            except a.Trap:alt=op;mut=value
            good.append(l.LocalCase('f'+str(len(good)),x,y,op,value,alt,mut))
    return good,bad
HEAD=''
TAIL='fn main()->i64{0i64}\n'
def source(rows,mutation=False):
    return ''.join(f'fn {r.name}()->i64{{let mut x:i64={r.x}i64;let y:i64={r.y}i64;x {SYMBOL[r.mutant_op if mutation else r.op]}=y;x}}\n' for r in rows)+TAIL
CHAIN='''fn prior()->i64{let mut x:i64=20i64;let old:i64=x;x+=1i64;x*=2i64;x=x-old;x+=old;x}
fn bits(a:i64)->i64{let mut x:i64=a;x^=1i64;x|=2i64;x&=7i64;x}
fn reset(a:i64)->i64{let mut x:i64=a;x^=7i64;let old:i64=x;x=20i64;x+=22i64;x^old}
fn setunknown(a:i64,b:i64)->i64{let mut x:i64=a;let old:i64=x;x=b;x^old}
fn boolstate(a:bool,b:bool)->bool{let mut x:bool=a;let old:bool=x;x=!x;x=b;old!=x}
fn reestablish()->i64{let mut x:i64=21i64;x=42i64;x/=2i64;x*=2i64;x}
fn shadowvalue()->i64{let mut x:i64=21i64;let y:i64=x;x+=1i64;let z:i64=x;x=y;x+z}
fn main()->i64{prior()}
'''
def chain_rows():
    rows=[a.Case('prior',(),42),a.Case('reestablish',(),42),a.Case('shadowvalue',(),43),a.Case('main',(),42)]
    for x in EDGES:
        rows.extend([a.Case('bits',(x,),((x^1)|2)&7),a.Case('reset',(x,),42^(x^7))])
        for y in EDGES:rows.append(a.Case('setunknown',(x,y),x^y))
    for x,y in itertools.product(a.BOOL,repeat=2):rows.append(a.Case('boolstate',(x,y),x!=y))
    return rows
BAD=[
 'fn f(a:i64)->i64{let mut x:i64=a;x+=1i64;x}',
 'fn f(a:i64)->i64{let mut x:i64=42i64;x=a;x+=1i64;x}',
 'fn f(a:i64)->i64{let mut x:i64=42i64;x^=a;x+=1i64;x}',
 'fn f(a:i64)->i64{let mut x:i64=2i64;x<<=a;x}',
 'fn f(a:i64)->i64{let mut x:i64=a;x*=0i64;x}',
 'fn id(a:i64)->i64{a} fn f()->i64{let mut x:i64=1i64;x=id(1i64);x*=0i64;x}',
 'fn f()->i64{let mut x:i64=9223372036854775807i64;x+=1i64;x=42i64;x}',
 'fn f()->i64{let mut x:i64=1i64;x=9223372036854775807i64;x+=1i64;x}',
 'fn f()->i64{let mut x:i64=42i64;x=true;x}',
 'fn f()->i64{let mut x:bool=true;x&=false;0i64}',
 'fn f()->i64{let mut x:i64=42i64;x=1i64;let x:i64=0i64;x}',
 'fn f()->i64{let x:i64=42i64;x+=1i64;x}',
 'fn f()->i64{let mut x:i64=42i64;if true{x=0i64;x}else{x}}',
 'fn f()->i64{let mut x:i64=42i64;let a:[i64;1]=[x];a[0]}',
 'fn f()->i64{let mut a:[i64;1]=[42i64];a[0]=0i64;a[0]}',
 'fn f()->i64{let mut x:i64=42i64;let y:&i64=&x;x}',
 'fn f()->i64{let mut x:i64;x=42i64;x}',
 'fn f()->i64{let mut x=42i64;x}',
 'fn f()->i64{let mut x:bool=true;x=false&&true;0i64}',
 'fn f()->i64{let mut x:i64=42i64;x=0i64;while true{x=42i64;}x}',
 'fn f(mut x:i64)->i64{x=42i64;x}',
]
def native(root,source,rows,rustc,checks='yes'):
    marker='fn main()->i64'
    if source.count(marker)!=1:raise ValueError('unexpected hosted fragment')
    driver='#![allow(unused_assignments,unused_mut,unused_variables)]\n'+source.replace(marker,'fn foreignentry()->i64',1)+'\nfn main(){\n'
    for r in rows:
        name='foreignentry' if r.name=='main' else r.name
        args=','.join(str(x).lower() if type(x) is bool else ('i64::MIN' if x==a.MIN else f'{x}i64') for x in r.args)
        driver+=f'println!("{{}}",{name}({args}));\n'
    driver+='}\n';p=root/f'driver-{checks}.rs';p.write_text(driver)
    exe=root/f'native-{checks}'
    a.invoke([rustc,'--edition=2024','-C',f'overflow-checks={checks}',p,'-o',exe],root)
    lines=a.invoke([exe],root).decode('ascii').splitlines()
    if len(lines)!=len(rows):raise ValueError('native output count differs')
    return [(line=='true') if type(row.result) is bool and line in ('true','false') else int(line) for line,row in zip(lines,rows)]
def qualify(binary,reference,cc,rustc,go,skip_reexports=False,reference_supports_mutable_rust=False):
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
        check(len(vals)==len(selected) and diff==desired and not wrong,'equivalence',(name,wrong,diff^desired))
        prev=route.get(name,{'tested':0,'mismatches':0,'expected_mismatches':0,'unexpected':[]})
        route[name]={'tested':prev['tested']+len(vals),'mismatches':prev['mismatches']+len(diff),'expected_mismatches':prev['expected_mismatches']+len(desired),'unexpected':[]}
    with tempfile.TemporaryDirectory(prefix='dur-ir8-known-rust-mutation-') as td:
        root=Path(td)
        def typed(*args,exe=binary,reject=False):return checked_invoke([exe,'typed',*args],root,reject=reject)
        p=root/'chain.rs';p.write_text(CHAIN)
        if reference_supports_mutable_rust:
            content=typed('import-source',p,'--from','rust')
            check(content==typed('import-source',p,'--from','rust',exe=reference),'prior-mutable-rust-source','exact prior source')
            prior=root/'prior-chain.dur';prior.write_bytes(content)
            check(typed('ir',prior)==typed('ir',prior,exe=reference),'prior-mutable-rust-ir','exact prior wire')
        else:typed('import-source',p,'--from','rust',exe=reference,reject=True);check(True,'baseline','prior Rust mut refused')
        wd=root/'chain';wd.mkdir();d=wd/'source.dur';d.write_bytes(typed('import-source',p,'--from','rust'));ir=wd/'source.durir';ir.write_bytes(typed('ir',d));rest=wd/'restored.dur';typed('recover',ir,'--out',rest)
        check(a.structural(typed('ir',rest))==a.structural(ir.read_bytes()),'chain-recovery','exact IR')
        nrows=chain_rows();v1=native(wd,CHAIN,nrows,rustc,'yes');v2=native(wd,CHAIN,nrows,rustc,'no')
        for i,r in enumerate(nrows):
            check(a.same(v1[i],r.result) and a.same(v2[i],r.result),'chain-native-modes',r)
            for path in (d,ir,rest):check(a.same(a.value(a.vm(binary,path,r)),r.result),'chain-vm',r)
        for mutation in (False,True):
            route={}
            for i,batch in enumerate(l.batches(rows)):
                wd=root/f'case-{int(mutation)}-{i}';wd.mkdir();text=source(batch,mutation);foreign=wd/'original.rs';foreign.write_text(text)
                d=wd/'source.dur';d.write_bytes(typed('import-source',foreign,'--from','rust'));ir=wd/'source.durir';ir.write_bytes(typed('ir',d));rest=wd/'restored.dur';typed('recover',ir,'--out',rest)
                check(a.structural(typed('ir',rest))==a.structural(ir.read_bytes()),'recovery','exact IR8 structure')
                funcs=l.ir_functions(ir.read_bytes());nrows=[a.Case(r.name,(),r.result) for r in batch]
                for r in batch:
                    ops=funcs[r.name];opcode=r.mutant_op if mutation else r.op
                    # Bitwise instruction tags are bitand/bitor/bitxor.
                    opcode={'and':'bitand','or':'bitor','xor':'bitxor'}.get(opcode,opcode)
                    check(all(x in ops for x in ('bind 0','bind 1','bind 2','local 0','local 1','local 2',opcode)),'retained-bind',(r.name,ops))
                for mode in ('yes','no'):
                    vals=native(wd,text,nrows+[a.Case('main',(),0)],rustc,mode)
                    check(vals[-1]==0,'native-main',mode);compare(route,'native_original_rust_'+mode,vals[:-1],batch,mutation)
                for path,name in [(d,'vm_source'),(ir,'vm_ir'),(rest,'vm_recovered')]:compare(route,name,[a.value(a.vm(binary,path,r)) for r in nrows],batch,mutation)
            if not skip_reexports:
                wd=root/f'reexport-{int(mutation)}';wd.mkdir();f=wd/'original.rs';f.write_text(source(subset,mutation));d=wd/'source.dur';d.write_bytes(typed('import-source',f,'--from','rust'));ir=wd/'source.durir';ir.write_bytes(typed('ir',d))
                nrows=[a.Case(r.name,(),r.result) for r in subset];old=tr.BOOL_FNS;tr.BOOL_FNS=set()
                try:
                    for target in ('c','rust','python','go'):compare(route,'native_reexport_'+target,tr.native_results(binary,ir,nrows,target,cc,rustc,go),subset,mutation)
                finally:tr.BOOL_FNS=old
            observations['mutant' if mutation else 'positive']=route
        badfile=root/'bad.rs';dest=root/'bad-output.dur'
        for x,y,op,kind in bad:
            row=l.LocalCase('f',x,y,op,0,op,0);text=source([row]);badfile.write_text(text);typed('import-source',badfile,'--from','rust','--out',dest,reject=True);check(not dest.exists() and badfile.read_text()==text,'arithmetic-refusal',(x,y,op,kind))
        for body in BAD:
            text=body+'\n'+TAIL;badfile.write_text(text);typed('import-source',badfile,'--from','rust','--out',dest,reject=True);check(not dest.exists() and badfile.read_text()==text,'unknown-refusal',body)
    return {'binary_sha256':a.sha(binary.read_bytes()),'reference_sha256':a.sha(reference.read_bytes()),'counts':dict(counts),'vectors':len(rows),'reexport_vectors':len(subset),'observations':observations,'proof':False}
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--dur',type=Path,required=True);p.add_argument('--reference',type=Path,required=True);p.add_argument('--cc',default='cc');p.add_argument('--rustc',default='rustc');p.add_argument('--go',required=True);p.add_argument('--skip-reexports',action='store_true');p.add_argument('--reference-supports-mutable-rust',action='store_true');p.add_argument('--report',type=Path)
    args=p.parse_args();result=qualify(args.dur,args.reference,args.cc,args.rustc,args.go,args.skip_reexports,args.reference_supports_mutable_rust);text=json.dumps(result,sort_keys=True,indent=2)+'\n'
    if args.report:
        with args.report.open('x') as file:file.write(text)
    print(text,end='')
