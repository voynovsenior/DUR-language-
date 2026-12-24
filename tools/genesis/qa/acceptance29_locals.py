#!/usr/bin/env python3
"""Independent proven immutable local i64 Go/Rust admission and finite oracle."""
from __future__ import annotations

import argparse
import collections
from dataclasses import dataclass
import itertools
import json
from pathlib import Path
import sys
import tempfile
import acceptance29 as a

EDGES=(a.MIN,a.MIN+1,-2,-1,0,1,2,a.MAX-1,a.MAX)
COUNTS=(0,1,2,7,31,32,62,63)


@dataclass(frozen=True)
class LocalCase:
    name:str
    x:int
    y:int
    op:str
    result:int
    mutant_op:str
    mutant_result:int


def calc(op,x,y):
    if op=='+':return a.checked(x+y)
    if op=='-':return a.checked(x-y)
    if op=='*':return a.checked(x*y)
    if op=='/':return a.quotient(x,y)
    if op=='%':return x-a.quotient(x,y)*y
    if op=='<<':return a.shift(x,y)
    if op=='>>':
        if not 0<=y<=63:raise a.Trap('invalid_shift')
        return x//2**y
    raise ValueError(op)


def corpus():
    good=[];bad=[];i=0
    for op in ('+','-','*','/','%','<<','>>'):
        domains=(EDGES,EDGES) if op not in ('<<','>>') else (EDGES,COUNTS+(-1,64,a.MAX))
        for x,y in itertools.product(*domains):
            try:value=calc(op,x,y)
            except a.Trap as exc:bad.append((x,y,op,str(exc)));continue
            alt={'/':'%','<<':'>>','+':'-'}.get(op,op)
            try:mut=calc(alt,x,y)
            except a.Trap:alt=op;mut=value
            good.append(LocalCase('f'+str(i),x,y,op,value,alt,mut));i+=1
    return good,bad


def body(row,lang,mutation=False):
    op=row.mutant_op if mutation else row.op
    if lang=='go':return f'func {row.name}() int64 {{var x int64 = {row.x};var y int64 = {row.y};var z int64=x {op} y;return z}}\n'
    return f'fn {row.name}()->i64{{let x:i64={row.x}i64;let y:i64={row.y}i64;let z:i64=x {op} y;z}}\n'


def source(rows,lang,mutation=False):
    return ('package main\n' if lang=='go' else '')+''.join(body(r,lang,mutation) for r in rows)+('func main() int64 {return 0}\n' if lang=='go' else 'fn main()->i64{0i64}\n')


def batches(rows,n=90):
    for i in range(0,len(rows),n):yield rows[i:i+n]


def representative(rows):
    selected=[]
    for op in dict.fromkeys(r.op for r in rows):
        group=[r for r in rows if r.op==op];indices={0,len(group)//2,len(group)-1}
        changed=[i for i,r in enumerate(group) if r.result!=r.mutant_result]
        if changed:indices.update((changed[0],changed[-1]))
        selected.extend(group[i] for i in sorted(indices))
    return selected

GO_CHAIN='''package main
func mixed() int64 {var x int64=-7;var y int64=3;var q int64=x/y;var r int64=x%y;return (q<<y)+r}
func maxsafe() int64 {var x int64=9223372036854775807;var y int64=1;var z int64=x-y;return z+y}
func minsafe() int64 {var x int64=-9223372036854775808;var y int64=1;var z int64=x+y;return z-y}
func chained() int64 {var x int64=5;var y int64=3;var z int64=x&y;return z<<y}
func main() int64 {return mixed()}
'''
RUST_CHAIN='''fn mixed()->i64{let x:i64=-7i64;let y:i64=3i64;let q:i64=x/y;let r:i64=x%y;(q<<y)+r}
fn maxsafe()->i64{let x:i64=9223372036854775807i64;let y:i64=1i64;let z:i64=x-y;z+y}
fn minsafe()->i64{let x:i64=-9223372036854775808i64;let y:i64=1i64;let z:i64=x+y;z-y}
fn chained()->i64{let x:i64=5i64;let y:i64=3i64;let z:i64=x&y;z<<y}
fn main()->i64{mixed()}
'''
CHAIN_ROWS=[a.Case('mixed',(),-17),a.Case('maxsafe',(),a.MAX),a.Case('minsafe',(),a.MIN),a.Case('chained',(),8),a.Case('main',(),-17)]

GO_BAD=[
 'func f(a int64) int64 {var x int64=a;return x+1}',
 'func id(a int64) int64{return a};func f() int64 {var x int64=id(1);return x+1}',
 'func f(a int64) int64 {var x int64=a;return x*0}',
 'func f(a int64) int64 {var x int64=2;return x<<a}',
 'func f() int64 {var n int64=2;return 1<<n}',
 'func f() int64 {var n int64=2;return 1>>n}',
 'func f() int64 {var x int64=1;var y int64=2;return x/(y-y)}',
 'func f() int64 {var x int64=9223372036854775807;var y int64=x+1;return y-1}',
 'func f() int64 {var x int64=-9223372036854775808;var y int64=-1;return x%y}',
 'func f() int64 {var x int64=1;x=2;return x+1}',
 'func f() int64 {var x int64=1;var x int64=2;return x+1}',
 'func f() int64 {var x=2;return x+1}',
 'func f() int64 {var x int64=1;var y int64=2;return x}',
 'func f() int64 {var x int64=1;if true{return x}else{return x/0}}',
]
RUST_BAD=[
 'fn f(a:i64)->i64{let x:i64=a;x+1i64}',
 'fn id(a:i64)->i64{a} fn f()->i64{let x:i64=id(1i64);x+1i64}',
 'fn f(a:i64)->i64{let x:i64=a;x*0i64}',
 'fn f(a:i64)->i64{let x:i64=2i64;x<<a}',
 'fn f()->i64{let x:i64=1i64;let y:i64=2i64;x/(y-y)}',
 'fn f()->i64{let x:i64=9223372036854775807i64;let y:i64=x+1i64;y-1i64}',
 'fn f()->i64{let x:i64=-9223372036854775808i64;let y:i64=-1i64;x%y}',
 'fn f()->i64{let mut x:i64=1i64;x=2i64;x+1i64}',
 'fn f()->i64{let x:i64=1i64;let x:i64=2i64;x+1i64}',
 'fn f()->i64{let x=2i64;x+1i64}',
 'fn f()->i64{let x:i64=1i64;if true{x}else{x/0i64}}',
]
OP={'+' : 'add','-':'sub','*':'mul','/':'div','%':'rem','<<':'shl','>>':'shr'}


def ir_functions(raw):
    funcs={};name=None
    for line in raw.decode('ascii').splitlines()[1:]:
        if line.startswith('fn '):name=line.split()[1];funcs[name]=[]
        elif line=='end':name=None
        elif name is not None:funcs[name].append(line)
    return funcs


def qualify(binary,reference,cc,rustc,go,skip_reexports=False,reference_supports_known_locals=False,candidate_supports_mutable_rust=False,reference_supports_mutable_rust=False,candidate_supports_mutable_go=False,reference_supports_mutable_go=False):
    binary=binary.resolve(strict=True);reference=reference.resolve(strict=True)
    import acceptance22 as rqa, acceptance24 as gqa
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]));import trinity_ir8 as tr
    rows,bad=corpus();subset=representative(rows);counts=collections.Counter();observations={}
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
    def native(wd,text,lang,testrows):
        nrows=[(r.name,(),r.result) for r in testrows]+[('main',(),0)]
        if lang=='rust':vals=rqa.native_observations(wd,text,'rust',nrows,cc,rustc)
        else:vals=gqa.native_observations(wd,text,'go',nrows,go)
        check(vals[-1]==0,'native-main','scratch driver main value')
        return vals[:-1]
    with tempfile.TemporaryDirectory(prefix='dur-ir8-known-locals-') as td:
        root=Path(td)
        def typed(*args,exe=binary,reject=False):return a.invoke([exe,'typed',*args],root,reject=reject)
        for lang,text in [('go',GO_CHAIN),('rust',RUST_CHAIN)]:
            p=root/('chain.go' if lang=='go' else 'chain.rs');p.write_text(text,encoding='ascii')
            if reference_supports_known_locals:
                imported=typed('import-source',p,'--from',lang)
                check(imported==typed('import-source',p,'--from',lang,exe=reference),'prior-local-source-bytes',lang)
                prior=root/('prior-'+lang+'.dur');prior.write_bytes(imported)
                check(typed('ir',prior)==typed('ir',prior,exe=reference),'prior-local-ir-bytes',lang)
            else:typed('import-source',p,'--from',lang,exe=reference,reject=True);check(True,'baseline','prior known-local refusal '+lang)
            wd=root/('chain-'+lang);wd.mkdir();d=wd/'source.dur';d.write_bytes(typed('import-source',p,'--from',lang));ir=wd/'source.durir';ir.write_bytes(typed('ir',d));rest=wd/'restored.dur';typed('recover',ir,'--out',rest)
            check(a.structural(typed('ir',rest))==a.structural(ir.read_bytes()),'chain-recovery',lang)
            nrows=[(r.name,(),r.result) for r in CHAIN_ROWS]
            vals=rqa.native_observations(wd,text,'rust',nrows,cc,rustc) if lang=='rust' else gqa.native_observations(wd,text,'go',nrows,go)
            for i,r in enumerate(CHAIN_ROWS):
                check(a.same(vals[i],r.result),'chain-native',(lang,r))
                for path in (d,ir,rest):check(a.same(a.value(a.vm(binary,path,r)),r.result),'chain-vm',(lang,r))
        for lang in ('go','rust'):
            shared=root/(lang+'-native-cache');shared.mkdir()
            for mutation in (False,True):
                route={}
                for i,batch in enumerate(batches(rows)):
                    wd=root/f'{lang}-{int(mutation)}-{i}';wd.mkdir();text=source(batch,lang,mutation);foreign=wd/('original.go' if lang=='go' else 'original.rs');foreign.write_text(text,encoding='ascii')
                    d=wd/'source.dur';d.write_bytes(typed('import-source',foreign,'--from',lang));ir=wd/'source.durir';ir.write_bytes(typed('ir',d));rest=wd/'restored.dur';typed('recover',ir,'--out',rest)
                    check(a.structural(typed('ir',rest))==a.structural(ir.read_bytes()),'recovery','exact IR8 structure')
                    funcs=ir_functions(ir.read_bytes())
                    for row in batch:
                        ops=funcs[row.name];opcode=OP[row.mutant_op if mutation else row.op]
                        check(all(x in ops for x in ('bind 0','bind 1','bind 2','local 0','local 1','local 2',opcode)),'retained-bind',(lang,row.name,ops))
                    vals=native(shared,text,lang,batch);compare(route,'native_original_'+lang,vals,batch,mutation)
                    for path,name in [(d,'vm_source'),(ir,'vm_ir'),(rest,'vm_recovered')]:
                        compare(route,name,[a.value(a.vm(binary,path,a.Case(r.name,(),r.result))) for r in batch],batch,mutation)
                if not skip_reexports:
                    wd=root/f'{lang}-reexport-{int(mutation)}';wd.mkdir();text=source(subset,lang,mutation);f=wd/('original.go' if lang=='go' else 'original.rs');f.write_text(text);d=wd/'source.dur';d.write_bytes(typed('import-source',f,'--from',lang));ir=wd/'source.durir';ir.write_bytes(typed('ir',d))
                    native_rows=[a.Case(r.name,(),r.result) for r in subset];old=tr.BOOL_FNS;tr.BOOL_FNS=set()
                    try:
                        for target in ('c','rust','python','go'):compare(route,'native_reexport_'+target,tr.native_results(binary,ir,native_rows,target,cc,rustc,go),subset,mutation)
                    finally:tr.BOOL_FNS=old
                observations[lang+('-mutant' if mutation else '-positive')]=route
            badfile=root/('bad.go' if lang=='go' else 'bad.rs');dest=root/'bad-output.dur'
            for x,y,op,kind in bad:
                row=LocalCase('f',x,y,op,0,op,0);badfile.write_text(source([row],lang));typed('import-source',badfile,'--from',lang,'--out',dest,reject=True);check(not dest.exists(),'arithmetic-refusal',(lang,x,y,op,kind))
            for body_text in GO_BAD if lang=='go' else RUST_BAD:
                text='package main\n'+body_text+'\nfunc main() int64{return 0}\n' if lang=='go' else body_text+'\nfn main()->i64{0i64}\n';badfile.write_text(text)
                if candidate_supports_mutable_go and lang=='go' and body_text=='func f() int64 {var x int64=1;x=2;return x+1}':
                    wd=root/'known-mutable-go';wd.mkdir();current=typed('import-source',badfile,'--from','go');d=wd/'source.dur';d.write_bytes(current);ir=wd/'source.durir';ir.write_bytes(typed('ir',d));rest=wd/'restored.dur';typed('recover',ir,'--out',rest)
                    if reference_supports_mutable_go:
                        check(current==typed('import-source',badfile,'--from','go',exe=reference) and typed('ir',d)==typed('ir',d,exe=reference),'mutable-go-baseline','exact prior source/IR')
                    else:typed('import-source',badfile,'--from','go',exe=reference,reject=True);check(True,'mutable-go-baseline','prior refusal')
                    row=a.Case('f',(),3)
                    check(gqa.native_observations(wd,text,'go',[('f',(),3),('main',(),0)],go)==[3,0] and all(a.value(a.vm(binary,x,row))==3 for x in (d,ir,rest)),'mutable-go-admitted','known Go mut native/VM')
                elif candidate_supports_mutable_rust and lang=='rust' and body_text=='fn f()->i64{let mut x:i64=1i64;x=2i64;x+1i64}':
                    wd=root/'known-mutable-rust';wd.mkdir();current=typed('import-source',badfile,'--from','rust');d=wd/'source.dur';d.write_bytes(current);ir=wd/'source.durir';ir.write_bytes(typed('ir',d));rest=wd/'restored.dur';typed('recover',ir,'--out',rest)
                    if reference_supports_mutable_rust:
                        check(current==typed('import-source',badfile,'--from','rust',exe=reference) and typed('ir',d)==typed('ir',d,exe=reference),'mutable-baseline','exact prior source/IR')
                    else:typed('import-source',badfile,'--from','rust',exe=reference,reject=True);check(True,'mutable-baseline','prior refusal')
                    row=a.Case('f',(),3)
                    # Original fixture initializes a value later overwritten;
                    # suppress only unused assignment in trusted hosted driver.
                    nativefile=wd/'native.rs';nativefile.write_text('#![allow(unused_assignments)]\n'+rqa.native_source(text,'rust',[(row.name,row.args,row.result),('main',(),0)]))
                    exe=wd/'native-run';a.invoke([rustc,'-C','overflow-checks=yes',nativefile,'-o',exe],wd)
                    check(a.invoke([exe],wd).decode().splitlines()==['3','0'] and all(a.value(a.vm(binary,x,row))==3 for x in (d,ir,rest)),'mutable-admitted','known Rust mut native/VM')
                else:
                    typed('import-source',badfile,'--from',lang,'--out',dest,reject=True);check(not dest.exists(),'unknown-refusal',(lang,body_text))
    return {'binary_sha256':a.sha(binary.read_bytes()),'reference_sha256':a.sha(reference.read_bytes()),'counts':dict(counts),
            'vectors_per_language':len(rows),'reexport_vectors_per_language':len(subset),'observations':observations,'proof':False}

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--dur',type=Path,required=True);p.add_argument('--reference',type=Path,required=True);p.add_argument('--cc',default='cc');p.add_argument('--rustc',default='rustc');p.add_argument('--go',required=True);p.add_argument('--skip-reexports',action='store_true');p.add_argument('--reference-supports-known-locals',action='store_true');p.add_argument('--candidate-supports-mutable-rust',action='store_true');p.add_argument('--reference-supports-mutable-rust',action='store_true');p.add_argument('--candidate-supports-mutable-go',action='store_true');p.add_argument('--reference-supports-mutable-go',action='store_true');p.add_argument('--report',type=Path)
    args=p.parse_args();result=qualify(args.dur,args.reference,args.cc,args.rustc,args.go,args.skip_reexports,args.reference_supports_known_locals,args.candidate_supports_mutable_rust,args.reference_supports_mutable_rust,args.candidate_supports_mutable_go,args.reference_supports_mutable_go);text=json.dumps(result,sort_keys=True,indent=2)+'\n'
    if args.report:
        with args.report.open('x') as file:file.write(text)
    print(text,end='')
