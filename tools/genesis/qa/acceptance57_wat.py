#!/usr/bin/env python3
"""Independent editable WAT Morph qualification with actual WABT and Node WebAssembly engine."""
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
import fs from 'node:fs';
import assert from 'node:assert/strict';
const bytes=fs.readFileSync(process.argv[2]);
assert(WebAssembly.validate(bytes));
const module=await WebAssembly.compile(bytes);
assert.deepEqual(WebAssembly.Module.imports(module),[]);
assert(WebAssembly.Module.exports(module).every(e=>e.kind==='function'));
const {exports:d}=await WebAssembly.instantiate(module);
const bools=new Set(['eq','ne','lt','le','gt','ge','beq','bne','bnotbool','lazyand','lazyor']);
const kinds={1:'overflow',2:'division_by_zero',3:'invalid_shift'};
for(const row of JSON.parse(fs.readFileSync(process.argv[3],'utf8'))){
 const args=row.args.map(v=>typeof v==='string'?BigInt(v):v?1:0);
 try {
   const v=d['dur_fn_'+row.name](...args);
   assert.equal(d.dur_last_trap(),0);
   if(bools.has(row.name)){assert(v===0||v===1);console.log(JSON.stringify(['bool',v===1]));}
   else{assert.equal(typeof v,'bigint');console.log(JSON.stringify(['i64',v.toString()]));}
 }catch(e){
   if(!(e instanceof WebAssembly.RuntimeError))throw e;
   const code=d.dur_last_trap();assert(kinds[code]);console.log(JSON.stringify(['trap',kinds[code]]));
 }
}
for(const bad of [2,-1]){
 assert.throws(()=>d.dur_fn_beq(bad,0),WebAssembly.RuntimeError);
 assert.equal(d.dur_last_trap(),4);
 assert.equal(d.dur_fn_main(),42n);
 assert.equal(d.dur_last_trap(),0);
}
"""
def main():
 ap=argparse.ArgumentParser()
 for a in ('candidate','baseline','node','wat2wasm'):ap.add_argument('--'+a,type=P,required=True)
 ap.add_argument("--allow-js-realpath-delta",action="store_true")
 p=ap.parse_args();c,b,node,wat2wasm=(q.resolve() for q in (p.candidate,p.baseline,p.node,p.wat2wasm))
 validator=wat2wasm.with_name('wasm-validate')
 assert digest(wat2wasm)=='03a9d82d25f372d735eb8c8a27373012d3e7a072a4258f3f5a3a4bd004e4a703'
 assert digest(validator)=='ebf60c773058e955401dab4bb12a7413e3483091266f8a94bab7120446c62098'
 assert invoke(node,wat2wasm,'--version').strip()==b'1.0.39'
 assert invoke(node,validator,'--version').strip()==b'1.0.39'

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
 # Additional multiplication reversal boundary products and dense shift
 # counts: near sqrt(MAX), 32-bit factors and signed endpoints.
 factors=[-4294967296,-3037000501,-3037000500,-3037000499,-2147483648,-65536,-3,3,65536,2147483647,3037000499,3037000500,3037000501,4294967296]
 rows += [('mul',args) for args in itertools.product(factors,repeat=2)]
 rows += [('mul',(rng.randint(-2**31,2**31-1),rng.randint(-2**31,2**31-1))) for _ in range(64)]
 rows += [(name,(n,k)) for name in ('shl','shr') for n in (MIN,-3,-1,0,1,3,MAX) for k in range(64)]
 report=dict(candidate_sha256=digest(c),baseline_sha256=digest(b),node_version=invoke(node,'--version').decode().strip(),wabt_version='1.0.39',wat2wasm_sha256=digest(wat2wasm),wasm_compiles=0,invalid_bool_traps=0,vectors_per_variant=len(rows),native_webassembly_observations=0,vm_observations=0,legacy_exact_wire=0,legacy_exact_exports=0,negative_import_refusals=0,trap_kinds={})
 previous=[]
 with tempfile.TemporaryDirectory() as work:
  for f in sorted((root/'examples/genesis').glob('typed*.dur')):

   old=subprocess.run([b,'typed','ir',f],capture_output=True,timeout=120)
   if old.returncode:continue
   assert invoke(c,'typed','ir',f)==old.stdout,f
   report['legacy_exact_wire']+=1
   for lang in ('c','rust','python','go','javascript','cpp','typescript','java'):
    previous_bytes=invoke(b,'typed','convert',f,'--to',lang)
    expected_bytes=expected_export(previous_bytes,lang,p.allow_js_realpath_delta)
    assert invoke(c,'typed','convert',f,'--to',lang)==expected_bytes,(f,lang)
    if expected_bytes==previous_bytes:report['legacy_exact_exports']+=1
    else:report['expected_js_wrapper_delta']=report.get('expected_js_wrapper_delta',0)+1
  for mut in [False,True]:
   d=P(work)/str(int(mut));d.mkdir();f=d/'source.dur';wire=d/'source.durir';wat=d/'module.wat'; wasm=d/'module.wasm';drv=d/'driver.mjs';inputs=d/'inputs.json'
   f.write_text(text.replace('return a^b;','return a|b;',1) if mut else text)
   invoke(c,'typed','ir',f,'--out',wire)
   source_wat=invoke(c,'typed','convert',f,'--to','wat')
   assert source_wat==invoke(c,'typed','convert',wire,'--to','webassembly')
   wat.write_bytes(source_wat)
   invoke(node,wat2wasm,wat,'-o',wasm)
   invoke(node,validator,wasm)
   assert wasm.read_bytes().startswith(b'\x00asm\x01\x00\x00\x00')
   report['wasm_compiles']+=1
   drv.write_text(DRIVER)
   inputs.write_text(json.dumps([{'name':name,'args':[v if type(v) is bool else str(v) for v in args]} for name,args in rows]))
   want=[calc(name,args,mut) for name,args in rows];previous.append(want)
   native=[json.loads(line) for line in invoke(node,drv,wasm,inputs).splitlines()]
   assert native==want,[(i,a,z) for i,(a,z) in enumerate(zip(native,want)) if a!=z][:8]
   report['native_webassembly_observations']+=len(rows)
   report['invalid_bool_traps']+=2
   for (name,args),expected in zip(rows,want):
    raw=json.loads(invoke(c,'typed','run',wire,'--function',name,*sum((['--arg',str(v).lower()] for v in args),[])))
    got=['trap',raw['trap']['kind']] if raw['outcome']=='trapped' else (['bool',raw['value']['bool']] if 'bool' in raw['value'] else ['i64',raw['value']['int']])
    assert got==expected,(name,args,got,expected)
    if got[0]=='trap':report['trap_kinds'][got[1]]=report['trap_kinds'].get(got[1],0)+1
   report['vm_observations']+=len(rows)
   for args in [('import-source',wat,'--from','wat'),('import',wasm,'--from','webassembly','--ir',wire)]:
    dest=d/'bad.dur'
    rc=subprocess.run([c,'typed',*args,'--out',dest],capture_output=True)
    assert rc.returncode!=0 and not dest.exists();report['negative_import_refusals']+=1
 report['intended_mutations']=sum(a!=b for a,b in zip(*previous));assert report['intended_mutations']>0
 assert set(report['trap_kinds'])=={'overflow','division_by_zero','invalid_shift'}
 print(json.dumps(report,indent=2))
if __name__=='__main__':main()
