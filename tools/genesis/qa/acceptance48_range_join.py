#!/usr/bin/env python3
"""Independent finite signed-bitwise mixed range/join oracle and wire qualification."""
import argparse, hashlib, itertools, json, pathlib, random, subprocess, tempfile
import sys
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]))
import trinity_ir8 as tr
from qa.acceptance32 import Case
P=pathlib.Path
def invoke(*args):return subprocess.check_output(args,timeout=120)
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def main():
 p=argparse.ArgumentParser()
 for a in ('candidate','baseline','rustc','go'):p.add_argument('--'+a,type=P,required=True)
 p.add_argument('--cc',default='cc');p=p.parse_args()
 c,b=p.candidate.resolve(),p.baseline.resolve()
 root=P(__file__).resolve().parents[3]; src=root/'examples/genesis/typed_range_join_demo.dur'; text=src.read_text()
 rng=random.Random(48749); seeds=[-(1<<63),(1<<63)-1,-42,0,-1,1,42]+[rng.randint(-(1<<63),(1<<63)-1) for _ in range(57)]
 out={'candidate_sha256':digest(c),'baseline_sha256':digest(b),'vm_observations':0,'native_reexports':0,'exact_prior_wire':0,'variants':2,'structural_recovery':0}
 results=[]
 with tempfile.TemporaryDirectory() as tmp:
  for f in sorted((root/'examples/genesis').glob('typed*.dur')):
   if f==src:continue
   old=subprocess.run([b,'typed','ir',f],capture_output=True,timeout=120)
   if old.returncode:continue
   assert invoke(c,'typed','ir',f)==old.stdout,f
   out['exact_prior_wire']+=1
  for mut in (0,1):
   d=P(tmp)/str(mut);d.mkdir(); s=d/'s.dur';ir=d/'s.durir';rec=d/'r.dur'
   s.write_text(text.replace('x ^= 13','x ^= 15') if mut else text)
   invoke(c,'typed','ir',s,'--out',ir)
   invoke(c,'typed','recover',ir,'--out',rec)
   assert tr.structural_ir(ir.read_bytes())==tr.structural_ir(invoke(c,'typed','ir',rec));out['structural_recovery']+=1
   rows=[]
   for flag,seed in itertools.product((False,True),seeds):
    x=seed
    for i in range(-1,2):x^=i
    x=x^(15 if mut else 13) if flag else x&-9
    for j in range(1,4):x^=j
    rows.append(Case('f',(flag,seed),x))
   results.append([r.result for r in rows])
   for f in (s,ir,rec):
    for row in rows:
     args=sum((['--arg',str(a).lower()] for a in row.args),[])
     got=json.loads(invoke(c,'typed','run',f,'--function','f',*args))
     assert got['outcome']=='returned' and int(got['value']['int'])==row.result
    out['vm_observations']+=len(rows)
   for lang in ('c','rust','go','python'):
    sample=rows[:8]+rows[64:72]
    assert tr.native_results(c,ir,sample,lang,p.cc,str(p.rustc.resolve()),str(p.go.resolve()))==[r.result for r in sample]
    out['native_reexports']+=len(sample)
 out['intended_mutations']=sum(a!=b for a,b in zip(*results));assert out['intended_mutations']==64
 print(json.dumps(out,indent=2))
if __name__=='__main__':main()
