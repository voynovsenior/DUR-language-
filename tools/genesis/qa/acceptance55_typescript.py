#!/usr/bin/env python3
"""Independent strict TypeScript compilation + Node BigInt qualification."""
import argparse, hashlib, itertools, json, pathlib, random, subprocess, tempfile
from expected_js_wrapper_delta import expected_export
P=pathlib.Path
MIN=-(1<<63);MAX=(1<<63)-1
class Trap(Exception): pass
def checked(n):
 if not MIN<=n<=MAX:raise Trap('overflow')
 return n
def div(a,b):
 if b==0:raise Trap('division_by_zero')
 if a==MIN and b==-1:raise Trap('overflow')
 q=abs(a)//abs(b)
 return -q if (a<0)!=(b<0) else q
def shift(a,b,left):
 if not 0<=b<=63:raise Trap('invalid_shift')
 return checked(a<<b) if left else a>>b
def calc(name,args,mut):
 try:
  if len(args)==2:a,b=args
  if len(args)==1:a,=args
  if name=='add':v=checked(a+b)
  elif name=='sub':v=checked(a-b)
  elif name=='mul':v=checked(a*b)
  elif name=='divi':v=div(a,b)
  elif name=='remi':v=a-div(a,b)*b
  elif name=='band':v=a&b
  elif name=='bor':v=a|b
  elif name=='bxor':v=a|b if mut else a^b
  elif name=='bnot':v=~a
  elif name=='shl':v=shift(a,b,True)
  elif name=='shr':v=shift(a,b,False)
  elif name=='neg':v=checked(-a)
  elif name in ('eq','beq'):v=a==b
  elif name in ('ne','bne'):v=a!=b
  elif name=='lt':v=a<b
  elif name=='le':v=a<=b
  elif name=='gt':v=a>b
  elif name=='ge':v=a>=b
  elif name=='bnotbool':v=not a
  elif name=='lazyand':v=a and div(1,b)>0
  elif name=='lazyor':v=a or div(1,b)>0
  elif name=='pick':
   flag,a,b=args
   v=checked(a+b) if flag else div(a,b)
  elif name=='eager':v=checked(checked(a+1)+div(1,b))
  elif name=='unused':checked(a+1);v=42
  elif name=='mixed':
   flag,seed=args
   x=seed
   for i in range(-1,2):x^=i
   x=x^13 if flag else x&-9
   for j in range(1,3):x^=j
   v=x
  elif name=='main':v=42
  else:raise AssertionError(name)
  return ['bool',v] if type(v) is bool else ['i64',str(v)]
 except Trap as e:return ['trap',str(e)]
def invoke(*args):return subprocess.check_output(args,timeout=120)
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
DRIVER=r"""
import * as d from './module.mjs';
import fs from 'node:fs';
for (const row of JSON.parse(fs.readFileSync(process.argv[2],'utf8'))) {
  const args=row.args.map(v=>typeof v==='string'?BigInt(v):v);
  try {
    const v=d['dur_fn_'+row.name](...args);
    if(typeof v==='bigint') console.log(JSON.stringify(['i64',v.toString()]));
    else if(typeof v==='boolean') console.log(JSON.stringify(['bool',v]));
    else throw new Error('DUR returned wrong type');
  } catch(e) {if(e instanceof d.DurTrap) console.log(JSON.stringify(['trap', e.kind]));else throw e;}
}
"""
def main():
 ap=argparse.ArgumentParser()
 for a in ('candidate','baseline','node','tsc'):ap.add_argument('--'+a,type=P,required=True)
 ap.add_argument("--allow-js-realpath-delta",action="store_true")
 p=ap.parse_args();c,b,node,tsc=(q.resolve() for q in (p.candidate,p.baseline,p.node,p.tsc))
 # Official typescript@5.9.3 npm archive pinned in docs. Verify the
 # launcher, shim and actual implementation before execution.
 checks={tsc:'8d5fa5bd883fec0979fc2004f1fe1d99aef40570155d550eadc0b03b55513bf0',
         tsc.parent.parent/'lib/tsc.js':'2cffde0b8c6760dfb0b5b0382bbb7e00ba6a8b2d981b9205b256a700a481d983',
         tsc.parent.parent/'lib/_tsc.js':'e8f349eabd48486bdb2bf9dc1a00c89d58297270c54b745838879e2859194419'}
 assert all(digest(f)==h for f,h in checks.items())
 assert invoke(node,tsc,'--version').strip()==b'Version 5.9.3'
 tsflags=['--strict','--target','ES2020','--module','NodeNext','--moduleResolution','NodeNext','--noEmitOnError','--pretty','false']

 root=P(__file__).resolve().parents[3];src=root/'examples/genesis/typed_javascript_demo.dur';text=src.read_text()
 rng=random.Random(53081);edge=[MIN,MIN+1,-64,-1,0,1,2,63,64,MAX-1,MAX]
 pairs=list(itertools.product(edge,repeat=2))+[(rng.randint(MIN,MAX),rng.randint(MIN,MAX)) for _ in range(24)]
 rows=[(name,args) for name in ('add','sub','mul','divi','remi','band','bor','bxor','shl','shr','eq','ne','lt','le','gt','ge') for args in pairs]
 rows += [(name,(n,)) for name in ('bnot','neg','unused') for n in edge]
 rows += [(name,(a,b)) for name in ('beq','bne') for a,b in itertools.product((False,True),repeat=2)]
 rows += [('bnotbool',(a,)) for a in (False,True)]
 rows += [(name,(a,b)) for name in ('lazyand','lazyor','mixed') for a,b in itertools.product((False,True),edge)]
 rows += [('pick',(a,b,c)) for a in (False,True) for b,c in pairs]
 rows += [('eager',args) for args in pairs]+[('main',())]
 report=dict(candidate_sha256=digest(c),baseline_sha256=digest(b),node_version=invoke(node,'--version').decode().strip(),tsc_version='5.9.3',tsc_implementation_sha256=checks[tsc.parent.parent/'lib/_tsc.js'],strict_compiles=0,compile_fail_cases=0,vectors_per_variant=len(rows),native_node_observations=0,vm_observations=0,legacy_exact_wire=0,legacy_exact_exports=0,negative_import_refusals=0,trap_kinds={})
 previous=[]
 with tempfile.TemporaryDirectory() as work:
  for f in sorted((root/'examples/genesis').glob('typed*.dur')):

   old=subprocess.run([b,'typed','ir',f],capture_output=True,timeout=120)
   if old.returncode:continue
   assert invoke(c,'typed','ir',f)==old.stdout,f
   report['legacy_exact_wire']+=1
   for lang in ('c','rust','python','go','javascript','cpp'):
    previous_bytes=invoke(b,'typed','convert',f,'--to',lang)
    expected_bytes=expected_export(previous_bytes,lang,p.allow_js_realpath_delta)
    assert invoke(c,'typed','convert',f,'--to',lang)==expected_bytes,(f,lang)
    if expected_bytes==previous_bytes:report['legacy_exact_exports']+=1
    else:report['expected_js_wrapper_delta']=report.get('expected_js_wrapper_delta',0)+1
  for mut in [False,True]:
   d=P(work)/str(int(mut));d.mkdir();f=d/'source.dur';wire=d/'source.durir';ts=d/'module.mts';drv=d/'driver.mjs';inputs=d/'inputs.json'
   f.write_text(text.replace('return a^b;','return a|b;',1) if mut else text)
   invoke(c,'typed','ir',f,'--out',wire)
   source_ts=invoke(c,'typed','convert',f,'--to','typescript')
   assert source_ts==invoke(c,'typed','convert',wire,'--to','ts')
   ts.write_bytes(source_ts)
   out=d/'compiled'
   consumer=d/'consumer.mts'
   consumer.write_text("import {dur_fn_main,dur_fn_add,dur_fn_beq} from './module.mjs'; const n: bigint=dur_fn_main(); const b:boolean=dur_fn_beq(true,false); if(n!==42n||b!==false||dur_fn_add(2n,3n)!==5n)throw new Error('typed result mismatch'); console.log(n.toString());")
   invoke(node,tsc,*tsflags,'--declaration','--outDir',out,ts,consumer)
   assert invoke(node,out/'consumer.mjs')==b'42\n'
   declaration=(out/'module.d.mts').read_text()
   assert 'dur_fn_main(): bigint' in declaration and 'dur_fn_beq(dur_arg_a: boolean, dur_arg_b: boolean): boolean' in declaration
   report['strict_compiles']+=1
   drv=out/'driver.mjs';drv.write_text(DRIVER)
   inputs.write_text(json.dumps([{'name':name,'args':[v if type(v) is bool else str(v) for v in args]} for name,args in rows]))
   want=[calc(name,args,mut) for name,args in rows];previous.append(want)
   native=[json.loads(line) for line in invoke(node,drv,inputs).splitlines()]
   assert native==want,[(i,a,z) for i,(a,z) in enumerate(zip(native,want)) if a!=z][:8]
   report['native_node_observations']+=len(rows)
   for expr in ["dur_fn_add(2,3n)","dur_fn_add(2n)","dur_fn_beq(1n,true)","const wrong:number=dur_fn_main()"]:
    bad=d/'bad.mts'; bad.write_text("import {dur_fn_add,dur_fn_main,dur_fn_beq} from './module.mjs';"+expr+";")
    badout=d/'badoutput'
    failure=subprocess.run([node,tsc,*tsflags,'--outDir',badout,ts,bad],capture_output=True,timeout=120)
    assert failure.returncode!=0 and (b'error TS2345' in failure.stdout or b'error TS2554' in failure.stdout or b'error TS2322' in failure.stdout)
    assert not badout.exists()
    report['compile_fail_cases']+=1
   for (name,args),expected in zip(rows,want):
    raw=json.loads(invoke(c,'typed','run',wire,'--function',name,*sum((['--arg',str(v).lower()] for v in args),[])))
    got=['trap',raw['trap']['kind']] if raw['outcome']=='trapped' else (['bool',raw['value']['bool']] if 'bool' in raw['value'] else ['i64',raw['value']['int']])
    assert got==expected,(name,args,got,expected)
    if got[0]=='trap':report['trap_kinds'][got[1]]=report['trap_kinds'].get(got[1],0)+1
   report['vm_observations']+=len(rows)
   for args in [('import-source',ts,'--from','typescript'),('import',ts,'--from','ts','--ir',wire)]:
    dest=d/'bad.dur'
    rc=subprocess.run([c,'typed',*args,'--out',dest],capture_output=True)
    assert rc.returncode!=0 and not dest.exists();report['negative_import_refusals']+=1
 report['intended_mutations']=sum(a!=b for a,b in zip(*previous));assert report['intended_mutations']>0
 assert set(report['trap_kinds'])=={'overflow','division_by_zero','invalid_shift'}
 print(json.dumps(report,indent=2))
if __name__=='__main__':main()
