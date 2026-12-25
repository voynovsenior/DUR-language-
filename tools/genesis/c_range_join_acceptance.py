#!/usr/bin/env python3
"""Actual native C11 and typed mixed-loop range/conditional differential qualification."""
import argparse, hashlib, itertools, json, pathlib, random, tempfile
import trinity_ir8 as tr
from qa.acceptance32 import Case
from c_range_acceptance import call
P=pathlib.Path
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def main():
 ap=argparse.ArgumentParser()
 for a in ('candidate','baseline','rustc','go'):ap.add_argument('--'+a,type=P,required=True)
 ap.add_argument('--cc',default='cc');p=ap.parse_args()
 c,b=p.candidate.resolve(),p.baseline.resolve()
 root=P(__file__).resolve().parents[2];fixtures=root/'examples/genesis/import'
 text=(fixtures/'typed_c_range_joins.c').read_text()
 rng=random.Random(50019);seeds=[-2**63,2**63-1,-42,0,-1,1,42]+[rng.randint(-2**63,2**63-1) for _ in range(121)]
 report=dict(candidate_sha256=digest(c),baseline_sha256=digest(b),vectors_per_variant=259,vm_observations=0,native_c_observations=0,native_reexport_observations=0,exact_prior_source_wire=0,recovery=0,negative_cases=0)
 results=[]
 with tempfile.TemporaryDirectory() as work:
  for f in sorted(fixtures.glob('typed*.c')):
   if f.name=='typed_c_range_joins.c':continue
   source=[call(q,'typed','import-source',f,'--from','c') for q in (b,c)]
   assert source[0]==source[1],f
   s=P(work)/(f.stem+'.dur');s.write_text(source[0])
   assert call(b,'typed','ir',s)==call(c,'typed','ir',s),f
   report['exact_prior_source_wire']+=1
  for mut in [False,True]:
   d=P(work)/str(int(mut));d.mkdir()
   f,s,ir,rec=[d/n for n in ('orig.c','s.dur','s.durir','r.dur')]
   # Mutate first selected loop site only.
   orig=text.replace('x ^= i','x |= i',1) if mut else text
   f.write_text(orig)
   call(c,'typed','import-source',f,'--from','c','--out',s)
   call(c,'typed','ir',s,'--out',ir)
   call(c,'typed','recover',ir,'--out',rec)
   assert tr.structural_ir(ir.read_bytes())==tr.structural_ir(call(c,'typed','ir',rec).encode());report['recovery']+=1
   rows=[]
   for n,bflag in itertools.product(seeds,(False,True)):
    x=n
    for i in range(-2,3): x=x|i if mut else x^i
    if bflag:x^=20
    for i in range(1,3):x^=i
    rows.append(Case('sample',(n,bflag),x))
   rows.extend([Case('empty',(),42),Case('edge',(),2**63-2),Case('main',(),42)])
   want=[r.result for r in rows];results.append(want)
   for artifact in (s,ir,rec):
    for row in rows:
     args=sum((['--arg',str(a).lower()] for a in row.args),[])
     v=json.loads(call(c,'typed','run',artifact,'--function',row.name,*args))
     assert v['outcome']=='returned' and int(v['value']['int'])==row.result,(artifact,row,v)
    report['vm_observations']+=len(rows)
   driver=orig.replace('int64_t main(void)','int64_t fragment_main(void)')+'\n#include <stdio.h>\n#include <inttypes.h>\nint main(void){\n'
   for row in rows:
    name='fragment_main' if row.name=='main' else row.name
    args=','.join(tr.arg_literal(x,'c') for x in row.args)
    driver+=f'printf("%" PRId64 "\\n", {name}({args}));\n'
   f.write_text(driver+'return 0;}\n')
   exe=d/'native'
   for mode in ('-O0','-O2'):
    call(p.cc,'-std=c11','-pedantic-errors','-Wall','-Wextra','-Werror',mode,'-fsanitize=undefined','-fno-sanitize-recover=all',f,'-o',exe)
    assert list(map(int,call(exe).split()))==want
    report['native_c_observations']+=len(rows)
   sample=rows[:16]+rows[-3:]
   for t in ('c','rust','python','go'):
    assert tr.native_results(c,ir,sample,t,p.cc,str(p.rustc.resolve()),str(p.go.resolve()))==[r.result for r in sample]
    report['native_reexport_observations']+=len(sample)
  for body in [
    "for(int64_t i=INT64_C(0);i<INT64_C(2);i++){x+=INT64_C(1);}x=i;for(int64_t i=INT64_C(0);i<INT64_C(2);i++){x+=i;}",
    "for(int64_t i=INT64_C(0);i<INT64_C(2);i++){x+=INT64_C(1);}for(int64_t j=INT64_C(0);j<INT64_C(2);j++){x+=i;}",
    "for(int64_t i=INT64_C(0);i<INT64_C(2);i++){x+=INT64_C(1);}if(i==INT64_C(1)){x=INT64_C(1);}else{x=INT64_C(0);}",
    "for(int64_t i=INT64_C(0);i<INT64_C(2);i++){x+=INT64_C(1);}for(int64_t i=INT64_C(0);i<INT64_C(0);i++){x+=INT64_C(1);}x=i;",
    "for(int64_t i=INT64_C(0);i<INT64_C(2);i++){x+=INT64_C(1);}for(int64_t i=INT64_C(0);i<INT64_C(2);i++){i=INT64_C(0);}",
    "for(int64_t i=INT64_C(0);i<INT64_C(2);i++){x+=INT64_C(1);}if(true){x=INT64_MAX;}else{x=INT64_MAX;}for(int64_t j=INT64_C(0);j<INT64_C(2);j++){x+=INT64_C(1);}",
    "for(int64_t i=INT64_C(0);i<INT64_C(2);i++){x+=INT64_C(1);}if(true){x=INT64_C(1);}else{x=INT64_C(2);}for(int64_t j=INT64_C(0);j<INT64_C(2);j++){x+=INT64_C(1);}",
    "for(int64_t i=INT64_C(0);i<INT64_C(2);i++){x+=INT64_C(1);}for(int64_t j=INT64_C(0);j<INT64_C(2);j++){for(int64_t k=INT64_C(0);k<INT64_C(2);k++){x+=k;}}",
    "for(int64_t i=INT64_C(0);i<INT64_C(2);i++){x+=INT64_C(1);}int64_t i=INT64_C(2);x^=INT64_C(1);",
  ]:
    f=P(work)/'bad.c';dest=P(work)/'bad.dur';f.write_text('#include <stdint.h>\n#include <stdbool.h>\nint64_t main(void){int64_t x=INT64_C(0);'+body+'return x;}')
    call(c,'typed','import-source',f,'--from','c','--out',dest,ok=False)
    assert not dest.exists();report['negative_cases']+=1
 report['intended_mutations']=sum(a!=b for a,b in zip(*results));assert report['intended_mutations']==256
 print(json.dumps(report,indent=2))
if __name__=='__main__':main()
