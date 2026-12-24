#!/usr/bin/env python3
"""Independent finite C11 portable signed witness import qualification."""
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
import acceptance27 as c

def calc(op,x,y):
    # C11 signed negative left shifts are undefined, signed negative right
    # shifts implementation-defined. Neither belongs in this portable lane.
    if op in ('<<','>>') and x<0:raise a.Trap('negative C shift operand')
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

HEAD='#include <stdint.h>\n#include <stdbool.h>\n'
TAIL='int64_t main(void){return INT64_C(0);}\n'
def source(rows,mutation=False):
    return HEAD+''.join(f'int64_t {r.name}(void){{const int64_t x={c.c_arg(r.x)};const int64_t y={c.c_arg(r.y)};const int64_t z=x {r.mutant_op if mutation else r.op} y;return z;}}\n' for r in rows)+TAIL

CHAIN=HEAD+'''int64_t mixed(void){const int64_t x=-INT64_C(7);const int64_t y=INT64_C(3);const int64_t q=x/y;const int64_t r=x%y;return q+r;}
int64_t maxsafe(void){const int64_t x=INT64_MAX;const int64_t y=INT64_C(1);const int64_t z=x-y;return z+y;}
int64_t minsafe(void){const int64_t x=INT64_MIN;const int64_t y=INT64_C(1);const int64_t z=x+y;return z-y;}
int64_t chained(void){const int64_t x=INT64_C(5);const int64_t y=INT64_C(3);const int64_t z=x&y;return z<<y;}
int64_t priority(void){const int64_t x=INT64_C(1);const int64_t y=INT64_C(2);return x+y<<y;}
int64_t main(void){return mixed();}
'''
CHAIN_ROWS=[a.Case('mixed',(),-3),a.Case('maxsafe',(),a.MAX),a.Case('minsafe',(),a.MIN),a.Case('chained',(),8),a.Case('priority',(),12),a.Case('main',(),-3)]
BAD=[
 'int64_t f(int64_t a){const int64_t x=a;return x+INT64_C(1);}',
 'int64_t id(int64_t a){return a;} int64_t f(void){const int64_t x=id(INT64_C(1));return x+INT64_C(1);}',
 'int64_t f(int64_t a){const int64_t x=a;return x*INT64_C(0);}',
 'int64_t f(int64_t a){const int64_t x=INT64_C(2);return x<<a;}',
 'int64_t f(void){const int64_t n=INT64_C(2);return 1<<n;}',
 'int64_t f(void){const int64_t n=INT64_C(2);return 1>>n;}',
 'int64_t f(void){const int64_t x=INT64_C(1);const int64_t y=INT64_C(2);return x/(y-y);}',
 'int64_t f(void){const int64_t x=INT64_MAX;const int64_t y=x+INT64_C(1);return y-INT64_C(1);}',
 'int64_t f(void){const int64_t x=INT64_MIN;const int64_t y=-INT64_C(1);return x%y;}',
 'int64_t f(void){const int64_t x=INT64_C(1);x=INT64_C(2);return x;}',
 'int64_t f(void){int64_t x=INT64_C(2);return x+INT64_C(1);}',
 'int64_t f(void){const int64_t x=INT64_C(1);const int64_t x=INT64_C(2);return x;}',
 'int64_t f(void){const int64_t x=INT64_C(1);if(true){return x;}else{return x/INT64_C(0);}}',
]

def qualify(binary,reference,cc,rustc,go,skip_reexports=False,reference_supports_known_c=False):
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
    with tempfile.TemporaryDirectory(prefix='dur-ir8-known-c-') as td:
        root=Path(td)
        def typed(*args,exe=binary,reject=False):return a.invoke([exe,'typed',*args],root,reject=reject)
        p=root/'chain.c';p.write_text(CHAIN,encoding='ascii')
        if reference_supports_known_c:
            imported=typed('import-source',p,'--from','c')
            check(imported==typed('import-source',p,'--from','c',exe=reference),'prior-local-source-bytes','c')
            prior=root/'prior-c.dur';prior.write_bytes(imported)
            check(typed('ir',prior)==typed('ir',prior,exe=reference),'prior-local-ir-bytes','c')
        else:typed('import-source',p,'--from','c',exe=reference,reject=True);check(True,'baseline','prior known C refusal')
        wd=root/'chain';wd.mkdir();d=wd/'source.dur';d.write_bytes(typed('import-source',p,'--from','c'));ir=wd/'source.durir';ir.write_bytes(typed('ir',d));rest=wd/'restored.dur';typed('recover',ir,'--out',rest)
        check(a.structural(typed('ir',rest))==a.structural(ir.read_bytes()),'chain-recovery','exact IR')
        vals=c.native_c(wd,CHAIN,CHAIN_ROWS,cc)
        for i,r in enumerate(CHAIN_ROWS):
            check(a.same(vals[i],r.result),'chain-native',r)
            for path in (d,ir,rest):check(a.same(a.value(a.vm(binary,path,r)),r.result),'chain-vm',r)
        for mutation in (False,True):
            route={}
            for i,batch in enumerate(l.batches(rows)):
                wd=root/f'case-{int(mutation)}-{i}';wd.mkdir();text=source(batch,mutation);foreign=wd/'original.c';foreign.write_text(text,encoding='ascii')
                d=wd/'source.dur';d.write_bytes(typed('import-source',foreign,'--from','c'));ir=wd/'source.durir';ir.write_bytes(typed('ir',d));rest=wd/'restored.dur';typed('recover',ir,'--out',rest)
                check(a.structural(typed('ir',rest))==a.structural(ir.read_bytes()),'recovery','exact IR8 structure')
                funcs=l.ir_functions(ir.read_bytes());nrows=[a.Case(r.name,(),r.result) for r in batch]
                for r in batch:
                    ops=funcs[r.name];opcode=l.OP[r.mutant_op if mutation else r.op]
                    check(all(x in ops for x in ('bind 0','bind 1','bind 2','local 0','local 1','local 2',opcode)),'retained-bind',(r.name,ops))
                native=c.native_c(wd,text,nrows+[a.Case('main',(),0)],cc)
                check(native[-1]==0,'native-main','scratch driver main value')
                compare(route,'native_original_c',native[:-1],batch,mutation)
                for path,name in [(d,'vm_source'),(ir,'vm_ir'),(rest,'vm_recovered')]:
                    compare(route,name,[a.value(a.vm(binary,path,r)) for r in nrows],batch,mutation)
            if not skip_reexports:
                wd=root/f'reexport-{int(mutation)}';wd.mkdir();f=wd/'original.c';f.write_text(source(subset,mutation));d=wd/'source.dur';d.write_bytes(typed('import-source',f,'--from','c'));ir=wd/'source.durir';ir.write_bytes(typed('ir',d))
                nrows=[a.Case(r.name,(),r.result) for r in subset];old=tr.BOOL_FNS;tr.BOOL_FNS=set()
                try:
                    for target in ('c','rust','python','go'):compare(route,'native_reexport_'+target,tr.native_results(binary,ir,nrows,target,cc,rustc,go),subset,mutation)
                finally:tr.BOOL_FNS=old
            observations['mutant' if mutation else 'positive']=route
        badfile=root/'bad.c';dest=root/'bad-output.dur'
        for x,y,op,kind in bad:
            row=l.LocalCase('f',x,y,op,0,op,0);text=source([row]);badfile.write_text(text);typed('import-source',badfile,'--from','c','--out',dest,reject=True);check(not dest.exists() and badfile.read_text()==text,'arithmetic-refusal',(x,y,op,kind))
        for body in BAD:
            text=HEAD+body+'\n'+TAIL;badfile.write_text(text);typed('import-source',badfile,'--from','c','--out',dest,reject=True);check(not dest.exists() and badfile.read_text()==text,'unknown-refusal',body)
    return {'binary_sha256':a.sha(binary.read_bytes()),'reference_sha256':a.sha(reference.read_bytes()),'counts':dict(counts),'vectors':len(rows),'reexport_vectors':len(subset),'observations':observations,'proof':False}

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--dur',type=Path,required=True);p.add_argument('--reference',type=Path,required=True);p.add_argument('--cc',default='cc');p.add_argument('--rustc',default='rustc');p.add_argument('--go',required=True);p.add_argument('--skip-reexports',action='store_true');p.add_argument('--reference-supports-known-c',action='store_true');p.add_argument('--report',type=Path)
    args=p.parse_args();result=qualify(args.dur,args.reference,args.cc,args.rustc,args.go,args.skip_reexports,args.reference_supports_known_c);text=json.dumps(result,sort_keys=True,indent=2)+'\n'
    if args.report:
        with args.report.open('x') as file:file.write(text)
    print(text,end='')
