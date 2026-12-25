#!/usr/bin/env python3
"""Exercise canonical C source loops against actual C11, VM, recovery and reexports."""
import argparse, hashlib, itertools, json, pathlib, random, tempfile
import trinity_ir8 as tr
from qa.acceptance32 import Case
from c_join_acceptance import call
P=pathlib.Path
def digest(path): return hashlib.sha256(path.read_bytes()).hexdigest()
def main():
 ap=argparse.ArgumentParser()
 for key in ('candidate','baseline','rustc','go'): ap.add_argument('--'+key,type=P,required=True)
 ap.add_argument('--cc',default='cc');p=ap.parse_args()
 cand,base=p.candidate.resolve(),p.baseline.resolve()
 root=P(__file__).resolve().parents[2]; fixtures=root/'examples/genesis/import'
 source=(fixtures/'typed_c_ranges.c').read_text()
 rng=random.Random(47109)
 seeds=[-(1<<63),(1<<63)-1,-42,-1,0,1,42]+[rng.randint(-(1<<63),(1<<63)-1) for _ in range(121)]
 report=dict(candidate_sha256=digest(cand),baseline_sha256=digest(base),vectors_per_variant=257,vm_observations=0,native_c_observations=0,native_reexport_observations=0,exact_legacy=0,recovered=0)
 expected_variants=[]
 with tempfile.TemporaryDirectory() as work:
  for mutant in (False,True):
   d=P(work)/str(int(mutant));d.mkdir()
   f,dur,ir,rec,ir2=[d/n for n in ('orig.c','orig.dur','orig.durir','rec.dur','rec.durir')]
   orig=source.replace('x ^= k','x |= k') if mutant else source
   f.write_text(orig)
   call(cand,'typed','import-source',f,'--from','c','--out',dur)
   call(cand,'typed','ir',dur,'--out',ir)
   call(cand,'typed','recover',ir,'--out',rec)
   call(cand,'typed','ir',rec,'--out',ir2)
   assert tr.structural_ir(ir.read_bytes())==tr.structural_ir(ir2.read_bytes()); report['recovered']+=1
   rows=[]
   for n,b in itertools.product(seeds,(False,True)):
    x=n
    for i in range(-2,3): x=x|i if mutant else x^i
    rows.append(Case('sample',(n,b),x^22 if b else x))
   rows.append(Case('main',(),42)); expected=[row.result for row in rows]; expected_variants.append(expected)
   for artifact in [dur,ir,rec]:
    for row in rows:
     args=sum((['--arg',str(a).lower()] for a in row.args),[])
     got=json.loads(call(cand,'typed','run',artifact,'--function',row.name,*args))
     assert got['outcome']=='returned' and int(got['value']['int'])==row.result,(artifact,row,got)
    report['vm_observations']+=len(rows)
   driver=orig.replace('int64_t main(void)','int64_t fragment_main(void)')+'\n#include <stdio.h>\n#include <inttypes.h>\nint main(void){\n'
   for row in rows:
    name='fragment_main' if row.name=='main' else row.name
    args=','.join(tr.arg_literal(a,'c') for a in row.args)
    driver+=f'printf("%" PRId64 "\\n", {name}({args}));\n'
   f.write_text(driver+'return 0;}\n')
   for mode in ('-O0','-O2'):
    exe=d/'native'
    call(p.cc,'-std=c11','-pedantic-errors','-Wall','-Wextra','-Werror',mode,'-fsanitize=undefined','-fno-sanitize-recover=all',f,'-o',exe)
    assert list(map(int,call(exe).split()))==expected
    report['native_c_observations']+=len(rows)
   sample=rows[:16]+rows[-1:]
   for lang in ('c','rust','go','python'):
    assert tr.native_results(cand,ir,sample,lang,p.cc,str(p.rustc.resolve()),str(p.go.resolve()))==[r.result for r in sample]
    report['native_reexport_observations']+=len(sample)
  for fixture in sorted(fixtures.glob('typed*.c')):
   if fixture.name in ('typed_c_ranges.c','typed_c_range_joins.c'): continue
   outputs=[]
   for compiler in (base,cand):
    dur=P(work)/(fixture.stem+'-'+str(len(outputs))+'.dur');ir=dur.with_suffix('.durir')
    call(compiler,'typed','import-source',fixture,'--from','c','--out',dur)
    call(compiler,'typed','ir',dur,'--out',ir)
    outputs.append((dur.read_bytes(),ir.read_bytes()))
   assert outputs[0]==outputs[1];report['exact_legacy']+=1
 report['intended_mutations']=sum(a!=b for a,b in zip(*expected_variants)); assert report['intended_mutations']==256
 print(json.dumps(report,indent=2))
if __name__=='__main__':main()
