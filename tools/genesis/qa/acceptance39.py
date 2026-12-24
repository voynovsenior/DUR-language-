#!/usr/bin/env python3
"""Independent C11 linear scalar mutation checked witness differential."""
import argparse,itertools,json,sys,tempfile
from pathlib import Path
import acceptance32 as a
import acceptance27 as cq
import acceptance30_c as oldc
from acceptance34 import checked_invoke
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import trinity_ir8 as tr
OPS={'add':'+','sub':'-','mul':'*','div':'/','rem':'%','and':'&','or':'|','xor':'^','shl':'<<','shr':'>>'}
EDGES=(a.MIN,a.MIN+1,-9,-1,0,1,7,a.MAX-1,a.MAX)
HEAD='#include <stdint.h>\n#include <stdbool.h>\n'
TAIL='int64_t main(void){return INT64_C(0);}\n'
def calc(op,x,y):
    # Independent host arbitrary precision oracle; only portable C11 int64_t arithmetic.
    if op=='add':v=x+y
    elif op=='sub':v=x-y
    elif op=='mul':v=x*y
    elif op in ('div','rem'):
        if y==0 or (x==a.MIN and y==-1):raise ValueError('invalid quotient')
        q=abs(x)//abs(y)*(-1 if (x<0)!=(y<0) else 1);v=q if op=='div' else x-q*y
    elif op in ('shl','shr'):
        if not 0<=y<=63 or x<0:raise ValueError('nonportable shift')
        v=x<<y if op=='shl' else x>>y
    elif op=='and':v=x&y
    elif op=='or':v=x|y
    elif op=='xor':v=x^y
    else:raise ValueError(op)
    if not a.MIN<=v<=a.MAX:raise ValueError('overflow')
    return v
def corpus():
    good=[];bad=[]
    for op in OPS:
        for x,y in itertools.product(EDGES,(-1,0,1,2,7,31,32,63,64,a.MAX) if op in ('shl','shr') else EDGES):
            try:v=calc(op,x,y)
            except ValueError:bad.append((x,y,op));continue
            alt={'add':'sub','div':'rem','shl':'shr','and':'or','xor':'and'}.get(op,op)
            try:w=calc(alt,x,y)
            except ValueError:alt=op;w=v
            good.append((f'f{len(good)}',x,y,op,v,alt,w))
    return good,bad
def source(rows,mut=False):
    return HEAD+''.join(f'int64_t {n}(void){{int64_t x={cq.c_arg(x)};const int64_t y={cq.c_arg(y)};x {OPS[m if mut else o]}=y;return x;}}\n' for n,x,y,o,v,m,w in rows)+TAIL
BAD=[
 'int64_t f(int64_t a){int64_t x=a;x+=INT64_C(1);return x;}',
 'int64_t f(int64_t a){int64_t x=INT64_C(42);x=a;x*=INT64_C(2);return x;}',
 'int64_t f(int64_t a){a=INT64_C(42);return a;}',
 'int64_t f(void){int64_t x; x=INT64_C(42);return x;}',
 'int64_t f(void){int64_t x=INT64_C(1);return x;}',
 'int64_t f(void){int64_t x=INT64_C(1);int64_t x=INT64_C(42);return x;}',
 'int64_t f(void){int64_t x=INT64_C(1);x=true;return x;}',
 'int64_t f(void){int64_t x=INT64_C(1);if(true){x=INT64_C(42);}else{x=INT64_C(0);}return x;}',
 'int64_t f(void){const int64_t x=INT64_C(1);x=INT64_C(42);return x;}',
]
def native(root,txt,rows,cc,opt):
    assert txt.count('int64_t main(void)')==1
    body=txt.replace('int64_t main(void)','int64_t foreign_entry(void)',1)+'\n#include <stdio.h>\n#include <inttypes.h>\nint main(void){\n'
    for row in rows:
        call=('foreign_entry' if row.name=='main' else row.name)+'('+','.join(cq.c_arg(x) for x in row.args)+')'
        body+=f'puts({call}?"true":"false");\n' if type(row.result) is bool else f'printf("%" PRId64 "\\n",{call});\n'
    body+='return 0;}\n'
    path=root/f'original-{opt}.c';path.write_text(body);exe=root/f'host-{opt}'
    a.invoke([cc,'-std=c11','-Wall','-Wextra','-Werror','-fsanitize=undefined','-fno-sanitize-recover=all',f'-{opt}',path,'-o',exe],root)
    lines=a.invoke([exe],root).decode('ascii').splitlines();assert len(lines)==len(rows)
    return [(v=='true') if type(r.result) is bool and v in ('true','false') else int(v) for r,v in zip(rows,lines)]
def qualify(binary,reference,rustc,go,cc,reference_supports_mutable_c=False,candidate_supports_c_joins=False,reference_supports_c_joins=False):
    binary=binary.resolve(strict=True);reference=reference.resolve(strict=True);stats={};counts={}
    def count(k):counts[k]=counts.get(k,0)+1
    rows,bad=corpus()
    def compare(key,values,original,expected):
        assert len(values)==len(expected)==len(original) and all(a.same(x,y) for x,y in zip(values,expected)),(key,[(x,y) for x,y in zip(values,expected) if not a.same(x,y)][:8])
        entry=stats.setdefault(key,{'tested':0,'mismatches':0,'expected_mismatches':0,'unexpected':[]})
        entry['tested']+=len(values);entry['mismatches']+=sum(not a.same(x,y) for x,y in zip(values,original));entry['expected_mismatches']+=sum(not a.same(x,y) for x,y in zip(expected,original))
        assert entry['mismatches']==entry['expected_mismatches']
    with tempfile.TemporaryDirectory(prefix='dur-phase42-c-mutation-qa-') as td:
        root=Path(td)
        def typed(*args,exe=binary,reject=False):return checked_invoke([exe,'typed',*args],root,reject=reject)
        previous=root/'prior.c'
        for prior in (oldc.CHAIN,oldc.source(oldc.corpus()[0][:24])):
            previous.write_text(prior);current=typed('import-source',previous,'--from','c');assert current==typed('import-source',previous,'--from','c',exe=reference);count('exact-prior-source')
            p=root/'prior.dur';p.write_bytes(current);assert typed('ir',p)==typed('ir',p,exe=reference);count('exact-prior-wire')
        subset=[]
        for op in OPS:
            group=[r for r in rows if r[3]==op];idx={0,len(group)//2,len(group)-1};changed=[i for i,r in enumerate(group) if r[4]!=r[6]]
            if changed:idx.update((changed[0],changed[-1]))
            subset.extend(group[i] for i in sorted(idx))
        for mut in (False,True):
            for i,batch in enumerate([rows[j:j+100] for j in range(0,len(rows),100)]):
                wd=root/f'batch-{mut}-{i}';wd.mkdir();p=wd/'original.c';text=source(batch,mut);p.write_text(text)
                if not reference_supports_mutable_c:typed('import-source',p,'--from','c',exe=reference,reject=True);count('prior-mutation-refusal')
                out=wd/'source.dur';out.write_bytes(typed('import-source',p,'--from','c'));ir=wd/'wire.durir';ir.write_bytes(typed('ir',out));assert typed('ir',ir)==ir.read_bytes()
                if reference_supports_mutable_c:assert typed('import-source',p,'--from','c',exe=reference)==out.read_bytes() and typed('ir',out,exe=reference)==ir.read_bytes();count('prior-mutable-source-wire')
                rec=wd/'recovered.dur';typed('recover',ir,'--out',rec);assert a.structural(typed('ir',rec))==a.structural(ir.read_bytes());count('recovery')
                orig=[r[4] for r in batch];expect=[r[6] if mut else r[4] for r in batch];cases=[a.Case(r[0],(),v) for r,v in zip(batch,expect)]
                for opt in ('O0','O2'):compare(f'{mut}-original-{opt}',native(wd,text,cases,cc,opt),orig,expect)
                for label,file in [('source',out),('wire',ir),('recovered',rec)]:compare(f'{mut}-{label}',[a.value(a.vm(binary,file,r)) for r in cases],orig,expect)
            wd=root/f'export-{mut}';wd.mkdir();p=wd/'original.c';p.write_text(source(subset,mut));out=wd/'source.dur';out.write_bytes(typed('import-source',p,'--from','c'));ir=wd/'wire.durir';ir.write_bytes(typed('ir',out));orig=[r[4] for r in subset];expect=[r[6] if mut else r[4] for r in subset]
            cases=[a.Case(r[0],(),v) for r,v in zip(subset,expect)]
            for t in ('c','rust','go','python'):compare(f'{mut}-native-{t}',tr.native_results(binary,ir,cases,t,cc,rustc,go),orig,expect)
        # Dynamic bitwise witness invalidation and reestablishment.
        chain=HEAD+'''int64_t f(int64_t a,int64_t b){int64_t x=a;x^=b;const int64_t old=x;x=INT64_C(20);x+=INT64_C(22);return x^old;}
bool flip(bool a){bool x=a;x=!x;return x;}
int64_t main(void){return f(INT64_C(0),INT64_C(0));}
'''
        wd=root/'chain';wd.mkdir();p=wd/'original.c';p.write_text(chain);out=wd/'source.dur';out.write_bytes(typed('import-source',p,'--from','c'));ir=wd/'wire.durir';ir.write_bytes(typed('ir',out));rec=wd/'recovered.dur';typed('recover',ir,'--out',rec);assert a.structural(typed('ir',rec))==a.structural(ir.read_bytes())
        if reference_supports_mutable_c:assert typed('import-source',p,'--from','c',exe=reference)==out.read_bytes() and typed('ir',out,exe=reference)==ir.read_bytes();count('prior-mutable-chain-source-wire')
        cases=[a.Case('f',(x,y),42^(x^y)) for x,y in itertools.product(EDGES,repeat=2)]+[a.Case('flip',(False,),True),a.Case('flip',(True,),False),a.Case('main',(),42)]
        exp=[r.result for r in cases]
        for opt in ('O0','O2'):compare('chain-original-'+opt,native(wd,chain,cases,cc,opt),exp,exp)
        for label,file in [('source',out),('wire',ir),('recovered',rec)]:compare('chain-'+label,[a.value(a.vm(binary,file,r)) for r in cases],exp,exp)
        badfile=root/'bad.c';dest=root/'bad.dur'
        for x,y,op in bad:
            text=source([('f',x,y,op,0,op,0)]);badfile.write_text(text);typed('import-source',badfile,'--from','c','--out',dest,reject=True);assert badfile.read_text()==text and not dest.exists()
        for text in BAD:
            full=HEAD+text+'\n'+TAIL;badfile.write_text(full)
            if candidate_supports_c_joins and text=='int64_t f(void){int64_t x=INT64_C(1);if(true){x=INT64_C(42);}else{x=INT64_C(0);}return x;}':
                wd=root/'admitted-join';wd.mkdir();current=typed('import-source',badfile,'--from','c');out=wd/'source.dur';out.write_bytes(current);ir=wd/'wire.durir';ir.write_bytes(typed('ir',out));rec=wd/'recovered.dur';typed('recover',ir,'--out',rec);assert typed('ir',ir)==ir.read_bytes() and a.structural(typed('ir',rec))==a.structural(ir.read_bytes())
                if reference_supports_c_joins:assert typed('import-source',badfile,'--from','c',exe=reference)==current and typed('ir',out,exe=reference)==ir.read_bytes()
                else:typed('import-source',badfile,'--from','c',exe=reference,reject=True)
                row=a.Case('f',(),42)
                for opt in ('O0','O2'):compare('admitted-join-original-'+opt,native(wd,full,[row],cc,opt),[42],[42])
                for label,file in [('source',out),('wire',ir),('recovered',rec)]:compare('admitted-join-'+label,[a.value(a.vm(binary,file,row))],[42],[42])
                for target in ('c','rust','go','python'):compare('admitted-join-native-'+target,tr.native_results(binary,ir,[row],target,cc,rustc,go),[42],[42])
            else:typed('import-source',badfile,'--from','c','--out',dest,reject=True);assert not dest.exists()
    return {'binary_sha256':a.sha(binary.read_bytes()),'reference_sha256':a.sha(reference.read_bytes()),'observations':stats,'counts':counts,'refusals':len(bad)+len(BAD)-int(candidate_supports_c_joins),'proof':False}
if __name__=='__main__':
    p=argparse.ArgumentParser()
    for flag in ('dur','reference','report'):p.add_argument('--'+flag,type=Path,required=True)
    for flag in ('rustc','go'):p.add_argument('--'+flag,required=True)
    p.add_argument('--cc',default='cc');p.add_argument('--reference-supports-mutable-c',action='store_true');p.add_argument('--candidate-supports-c-joins',action='store_true');p.add_argument('--reference-supports-c-joins',action='store_true');x=p.parse_args()
    res=qualify(x.dur,x.reference,x.rustc,x.go,x.cc,x.reference_supports_mutable_c,x.candidate_supports_c_joins,x.reference_supports_c_joins);x.report.write_text(json.dumps(res,indent=2)+'\n')
