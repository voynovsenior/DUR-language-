#!/usr/bin/env python3
"""Actual native Go and typed mixed-loop range/conditional differential qualification."""
import argparse, hashlib, itertools, json, pathlib, random, tempfile,sys
import trinity_ir8 as tr
import os
from qa.acceptance32 import Case
from go_range_acceptance import call
P=pathlib.Path
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def main():
 ap=argparse.ArgumentParser()
 for a in ('candidate','baseline','rustc','go'):ap.add_argument('--'+a,type=P,required=True)
 ap.add_argument('--cc',default='cc');p=ap.parse_args()
 c,b=p.candidate.resolve(),p.baseline.resolve()
 root=P(__file__).resolve().parents[2];fixtures=root/'examples/genesis/import'
 text=(fixtures/'typed_go_range_joins.go').read_text()
 rng=random.Random(50019);seeds=[-2**63,2**63-1,-42,0,-1,1,42]+[rng.randint(-2**63,2**63-1) for _ in range(121)]
 report=dict(candidate_sha256=digest(c),baseline_sha256=digest(b),vectors_per_variant=259,vm_observations=0,native_go_observations=0,native_reexport_observations=0,exact_prior_source_wire=0,recovery=0,negative_cases=0)
 results=[]
 with tempfile.TemporaryDirectory() as work:
  for f in sorted(fixtures.glob('typed*.go')):
   if f.name=='typed_go_range_joins.go':continue
   source=[call(q,'typed','import-source',f,'--from','go') for q in (b,c)]
   assert source[0]==source[1],f
   s=P(work)/(f.stem+'.dur');s.write_text(source[0])
   assert call(b,'typed','ir',s)==call(c,'typed','ir',s),f
   report['exact_prior_source_wire']+=1
  for mut in [False,True]:
   d=P(work)/str(int(mut));d.mkdir()
   f,s,ir,rec=[d/n for n in ('orig.go','s.dur','s.durir','r.dur')]
   # Mutate first selected loop site only.
   orig=text.replace('x ^= i','x |= i',1) if mut else text
   f.write_text(orig)
   call(c,'typed','import-source',f,'--from','go','--out',s)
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
   driver=orig.replace('func main() int64','func fragmentMain() int64').replace('package main','package main\nimport "fmt"',1)+'\nfunc main(){\n'
   for row in rows:
    name='fragmentMain' if row.name=='main' else row.name
    args=','.join(tr.arg_literal(x,'go') for x in row.args)
    driver+=f'fmt.Println({name}({args}));\n'
   f.write_text(driver+'}\n')
   env=dict(os.environ,GOTOOLCHAIN='local',GOPROXY='off',GOSUMDB='off')
   exe=d/'native'
   for flags in ([],['-gcflags=all=-N -l']):
    call(p.go.resolve(),'build',*flags,'-o',exe,f,env=env)
    assert list(map(int,call(exe).split()))==want
    report['native_go_observations']+=len(rows)
   sample=rows[:16]+rows[-3:]
   for t in ('c','rust','python','go'):
    assert tr.native_results(c,ir,sample,t,p.cc,str(p.rustc.resolve()),str(p.go.resolve()))==[r.result for r in sample]
    report['native_reexport_observations']+=len(sample)
  for body in [
    "for i:=int64(0);i<int64(2);i++{x+=1};x=i;for i:=int64(0);i<int64(2);i++{x+=i}",
    "for i:=int64(0);i<int64(2);i++{x+=1};for j:=int64(0);j<int64(2);j++{x+=i}",
    "for i:=int64(0);i<int64(2);i++{x+=1};if i==1{x=1}else{x=0}",
    "for i:=int64(0);i<int64(2);i++{x+=1};for i:=int64(0);i<int64(0);i++{x+=1};x=i",
    "for i:=int64(0);i<int64(2);i++{x+=1};for i:=int64(0);i<int64(2);i++{i=0}",
    "for i:=int64(0);i<int64(2);i++{x+=1};if true{x=9223372036854775807}else{x=9223372036854775807};for j:=int64(0);j<int64(2);j++{x+=1}",
    "for i:=int64(0);i<int64(2);i++{x+=1};if true{x=1}else{x=2};for j:=int64(0);j<int64(2);j++{x+=1}",
    "for i:=int64(0);i<int64(2);i++{x+=1};for j:=int64(0);j<int64(2);j++{for k:=int64(0);k<int64(2);k++{x+=k}}",
    "for i:=int64(0);i<int64(2);i++{x+=1};var i int64=2; x^=1",
  ]:
    f=P(work)/'bad.go';dest=P(work)/'bad.dur';f.write_text('package main\nfunc main() int64{var x int64=0;'+body+';return x}\n')
    call(c,'typed','import-source',f,'--from','go','--out',dest,ok=False)
    assert not dest.exists();report['negative_cases']+=1
 report['intended_mutations']=sum(a!=b for a,b in zip(*results));assert report['intended_mutations']==256
 print(json.dumps(report,indent=2))
if __name__=='__main__':main()
