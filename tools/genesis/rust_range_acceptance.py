#!/usr/bin/env python3
"""Native checked/unchecked debug-release Rust and typed IR bounded-range qualification."""
import argparse, hashlib, itertools, json, pathlib, random, tempfile
import trinity_ir8 as tr
from qa.acceptance32 import Case
from rust_join_acceptance import call
P=pathlib.Path
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def main():
 ap=argparse.ArgumentParser()
 for a in ('candidate','baseline','rustc','go'):ap.add_argument('--'+a,type=P,required=True)
 ap.add_argument('--cc',default='cc');p=ap.parse_args()
 c,b=p.candidate.resolve(),p.baseline.resolve();r=p.rustc.resolve()
 root=P(__file__).resolve().parents[2];fixtures=root/'examples/genesis/import'
 text=(fixtures/'typed_rust_ranges.rs').read_text()
 rng=random.Random(49219);seeds=[-2**63,2**63-1,-42,0,-1,1,42]+[rng.randint(-2**63,2**63-1) for _ in range(121)]
 report={'candidate_sha256':digest(c),'baseline_sha256':digest(b),'vectors_per_variant':261,'vm_observations':0,'native_original_observations':0,'native_reexport_observations':0,'exact_prior_source_wire':0,'recovery':0,'new_negative_cases':0}
 results=[]
 with tempfile.TemporaryDirectory() as work:
  for f in sorted(fixtures.glob('typed*.rs')):
   if f.name=='typed_rust_ranges.rs':continue
   prior=[call(q,'typed','import-source',f,'--from','rust') for q in (b,c)]
   assert prior[0]==prior[1],f
   s=P(work)/(f.stem+'.dur');s.write_text(prior[0])
   assert call(b,'typed','ir',s)==call(c,'typed','ir',s),f
   report['exact_prior_source_wire']+=1
  for mut in [False,True]:
   d=P(work)/str(int(mut));d.mkdir()
   f,s,ir,rec=[d/n for n in ('orig.rs','s.dur','s.durir','r.dur')]
   orig=text.replace('x ^= k','x |= k') if mut else text
   f.write_text(orig)
   call(c,'typed','import-source',f,'--from','rust','--out',s)
   call(c,'typed','ir',s,'--out',ir)
   call(c,'typed','recover',ir,'--out',rec)
   assert tr.structural_ir(ir.read_bytes())==tr.structural_ir(call(c,'typed','ir',rec).encode());report['recovery']+=1
   rows=[]
   for n,bflag in itertools.product(seeds,(False,True)):
    x=n
    for k in range(-2,3):x=x|k if mut else x^k
    if bflag:x^=20
    for j in range(1,3):x^=j
    rows.append(Case('sample',(n,bflag),x))
   rows.extend([Case('empty',(),42),Case('maxedge',(),2**63-2),Case('minedge',(),-2**63+1),Case('full',(),42),Case('main',(),42)]);want=[r.result for r in rows];results.append(want)
   for artifact in (s,ir,rec):
    for row in rows:
     args=sum((['--arg',str(a).lower()] for a in row.args),[])
     v=json.loads(call(c,'typed','run',artifact,'--function',row.name,*args))
     assert v['outcome']=='returned' and int(v['value']['int'])==row.result,(artifact,row,v)
    report['vm_observations']+=len(rows)
   native=orig.replace('fn main() -> i64','fn fragment_main() -> i64')+'\nfn main(){\n'
   for row in rows:
    name='fragment_main' if row.name=='main' else row.name
    args=','.join(tr.arg_literal(x,'rust') for x in row.args)
    native+=f'println!("{{}}", {name}({args}));\n'
   f.write_text(native+'}\n')
   for flags in [('opt-level=0','overflow-checks=yes'),('opt-level=3','overflow-checks=yes'),('opt-level=3','overflow-checks=no')]:
    exe=d/'native'
    call(r,'--edition=2021','-C',flags[0],'-C',flags[1],'-Dwarnings',f,'-o',exe)
    assert list(map(int,call(exe).split()))==want
    report['native_original_observations']+=len(rows)
   sample=rows[:16]+rows[-5:]
   for t in ('c','rust','python','go'):
    assert tr.native_results(c,ir,sample,t,p.cc,str(r),str(p.go.resolve()))==[x.result for x in sample]
    report['native_reexport_observations']+=len(sample)
  for body in [
    "for i in 0i64..=3i64{x=i;}","for i in 0i64..33i64{x=i;}","for i in 0..3{x=i;}",
    "for i in -1i64..2i64{x/=i;}","for i in 0i64..2i64{x=i;}x=i;",
    "for i in 0i64..2i64{i=1i64;}","for x in 0i64..2i64{x=x;}",
    "let n:i64=3i64;for i in 0i64..n{x=i;}","for i in 0i64..2i64{x=9223372036854775807i64;x+=i;}",
    "for i in 0i64..2i64{break;}","for i in 0i64..2i64{for j in 0i64..1i64{x+=j;}}",
  ]:
    f=P(work)/'bad.rs';dest=P(work)/'bad.dur';f.write_text('fn main()->i64{let mut x:i64=0i64;'+body+'x}')
    call(c,'typed','import-source',f,'--from','rust','--out',dest,ok=False)
    assert not dest.exists();report['new_negative_cases']+=1
 report['intended_mutations']=sum(a!=b for a,b in zip(*results));assert report['intended_mutations']==256
 print(json.dumps(report,indent=2))
if __name__=='__main__':main()
