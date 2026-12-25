#!/usr/bin/env python3
"""Actual WABT+Node source-only stack decompilation qualification."""
import argparse,itertools,json,os,pathlib,random,subprocess,tempfile,sys
from acceptance65_project_morph import digest,invoke,typed,refusal
P=pathlib.Path
sys.path.insert(0,str(P(__file__).resolve().parents[1]))
import trinity_ir8 as tr
tr.BOOL_FNS=set()
MIN,MAX=-(1<<63),(1<<63)-1

def oracle(name,args,mut):
 if name=='bits':a,b=args;return (a&b)|(a|b) if mut else (a&b)^(a|b)
 if name=='mix':a,b=args;return a^b
 if name=='nested':a,b=args;return (a^b)&b
 if name=='invert':return ~args[0]
 if name in ('main','ordered'):return 42
 if name=='minimum':return MIN
 if name=='maximum':return MAX
 raise AssertionError(name)

DRIVER=r"""
import fs from 'node:fs';
import assert from 'node:assert/strict';
const wasm=fs.readFileSync(process.argv[2]);
assert(WebAssembly.validate(wasm));
const m=await WebAssembly.compile(wasm);
assert.deepEqual(WebAssembly.Module.imports(m),[]);
assert(WebAssembly.Module.exports(m).every(e=>e.kind==='function'));
const {exports:d}=await WebAssembly.instantiate(m);
const generated=process.argv[4]==='generated';
for (const row of JSON.parse(fs.readFileSync(process.argv[3],'utf8'))){
 const f=d[(generated?'dur_fn_':'')+row.name];
 const v=f(...row.args.map(BigInt));
 assert.equal(typeof v,'bigint');
 if(generated) assert.equal(d.dur_last_trap(),0);
 console.log(v.toString());
}
"""
def native(node,wabt,root,source,rows,generated):
 root.mkdir();wat=root/'module.wat';wat.write_text(source);wasm=root/'module.wasm';drv=root/'driver.mjs';drv.write_text(DRIVER);inp=root/'rows.json'
 inp.write_text(json.dumps([{'name':n,'args':[str(v) for v in aa]} for n,aa in rows]))
 invoke(node,wabt,wat,'-o',wasm);invoke(node,wabt.with_name('wasm-validate'),wasm)
 assert wasm.read_bytes().startswith(b'\x00asm\x01\x00\x00\x00')
 return [int(v) for v in invoke(node,drv,wasm,inp,'generated' if generated else 'original').splitlines()],wat

def main():
 ap=argparse.ArgumentParser()
 for a in ('candidate','baseline','dur-cli','node','wat2wasm','rustc','go'):ap.add_argument('--'+a,type=P,required=True)
 ap.add_argument('--cc',default='cc');p=ap.parse_args();c,b,dur,node,wabt,rustc,go=(x.resolve() for x in (p.candidate,p.baseline,p.dur_cli,p.node,p.wat2wasm,p.rustc,p.go))
 validator=wabt.with_name('wasm-validate')
 assert digest(wabt)=='03a9d82d25f372d735eb8c8a27373012d3e7a072a4258f3f5a3a4bd004e4a703' and digest(validator)=='ebf60c773058e955401dab4bb12a7413e3483091266f8a94bab7120446c62098'
 assert invoke(node,wabt,'--version').strip()==invoke(node,validator,'--version').strip()==b'1.0.39'
 ex=P(__file__).resolve().parents[3]/'examples/genesis';source=(ex/'import_wat_demo.wat').read_text();rng=random.Random(76081)
 edge=[MIN,MIN+1,-65,-1,0,1,2,63,64,MAX];pairs=list(itertools.product(edge,repeat=2))+[(rng.randint(MIN,MAX),rng.randint(MIN,MAX)) for _ in range(24)]
 rows=[(n,a) for n in ('bits','mix','nested') for a in pairs]+[('invert',(a,)) for a in edge]+[(n,()) for n in ('main','ordered','minimum','maximum')]
 report={'candidate_sha256':digest(c),'baseline_sha256':digest(b),'dur_cli_sha256':digest(dur),'node_version':invoke(node,'--version').decode().strip(),'node_sha256':digest(node),'wabt_version':'1.0.39','wat2wasm_sha256':digest(wabt),'validator_sha256':digest(validator),'vectors_per_variant':len(rows),'native_original_wat':0,'native_reexport_wat':0,'vm':0,'native_reexport_c':0,'native_reexport_rust':0,'native_reexport_go':0,'native_reexport_python':0,'old_source_wire_exact':0,'old_ir_exact':0,'old_export_exact':0,'source_wire_roundtrip':0,'prior_route_refusals':0,'native_compiles':0,'negative_refusals':0,'native_malformed_controls':0,'native_wrap_controls':0,'native_trap_controls':0,'mutant_changes_per_route':0,'unexpected':0,'proof':False}
 with tempfile.TemporaryDirectory() as td:
  d=P(td)
  for f in sorted(list((ex/'import').glob('typed*'))+[ex/'import_javascript_demo.mjs',ex/'import_typescript_demo.mts',ex/'JavaScalar.java',ex/'import_kotlin_demo.kt',ex/'import_csharp_demo.cs',ex/'import_swift_demo.swift',ex/'import_zig_demo.zig',ex/'import_cpp_demo.cpp']):
   lang={'.c':'c','.rs':'rust','.py':'python','.go':'go','.mjs':'js','.mts':'ts','.java':'java','.kt':'kotlin','.cs':'cs','.swift':'swift','.zig':'zig','.cpp':'cpp'}.get(f.suffix)
   if not lang:continue
   old=subprocess.run([b,'typed','import-source',f,'--from',lang],capture_output=True,timeout=120)
   if old.returncode:continue
   new=typed(c,'import-source',f,'--from',lang);assert new==old.stdout,f;out=d/'previous.dur';out.write_bytes(new);assert typed(c,'ir',out)==typed(b,'ir',out);report['old_source_wire_exact']+=1
  for f in sorted(ex.glob('typed*.dur')):
   old=subprocess.run([b,'typed','ir',f],capture_output=True,timeout=120)
   if old.returncode:continue
   assert typed(c,'ir',f)==old.stdout,f;report['old_ir_exact']+=1
   for lang in ('c','rust','python','go','javascript','cpp','typescript','java','wat','zig','kotlin','csharp','swift'):
    assert typed(c,'convert',f,'--to',lang)==typed(b,'convert',f,'--to',lang),(f,lang);report['old_export_exact']+=1
  for mut in (False,True):
   wd=d/str(mut);wd.mkdir();original=source.replace('i64.xor)','i64.or)',1) if mut else source;f=wd/'source.wat';f.write_text(original)
   refusal(b,'import-source',f,'--from','wat');report['prior_route_refusals']+=1
   out=wd/'source.dur';out.write_bytes(typed(c,'import-source',f,'--from','wat'));assert typed(dur,'import-source',f,'--from','webassembly')==out.read_bytes()
   wire=wd/'source.durir';wire.write_bytes(typed(c,'ir',out));assert typed(c,'ir',wire)==wire.read_bytes();report['source_wire_roundtrip']+=1
   want=[oracle(n,a,mut) for n,a in rows];spec=[tr.Case(n,a,v) for (n,a),v in zip(rows,want)]
   def check(k,v):assert len(v)==len(want) and all(type(a)==type(b) and a==b for a,b in zip(v,want)),(k,[(i,a,b) for i,(a,b) in enumerate(zip(v,want)) if a!=b][:6]);report[k]+=len(want)
   v,orig=native(node,wabt,wd/'orig',original,rows,False);report['native_compiles']+=1;check('native_original_wat',v)
   v,gen=native(node,wabt,wd/'gen',typed(c,'convert',wire,'--to','wat').decode(),rows,True);report['native_compiles']+=1;check('native_reexport_wat',v)
   for args in (('import-source',gen,'--from','wat'),('import',gen,'--from','wat','--ir',wire)):
    dst=wd/'no.dur';refusal(c,*args,'--out',dst);assert not dst.exists();report['negative_refusals']+=1
   v=[]
   for n,a in rows:
    j=json.loads(typed(c,'run',wire,'--function',n,*sum((['--arg',str(x)] for x in a),[])));assert j['outcome']=='returned';v.append(int(j['value']['int']))
   check('vm',v)
   for t in ('c','rust','go','python'):check('native_reexport_'+t,tr.native_results(c,wire,spec,t,p.cc,str(rustc),str(go)))
  H='(module (func $main (export "main") (result i64) %s))'
  malformed=[H%s for s in ('i64.add','i64.const 1 i64.const 2','local.get $missing','i32.const 1','call $missing','i64.const','i64.const 18446744073709551616','i64.const 1 i64.xor')]
  extra=[H%s for s in ('i64.const 0x2a','i64.const 01','i64.const +42','i64.const -0','i64.const 18446744073709551615','i64.const 1 i64.const 1 i64.shl','i64.const 1 drop i64.const 42','(i64.const 42)','i64.const 42 return','i64.const 42 ;; comment\n','i64.const 42 (; hidden ;)','i64.const 42 i64.clz','i64.const 42 i64.eqz','i64.const 1 i64.const 0 i64.div_u')]
  extra += [source.replace('(export "bits")','(export "other")'),source.replace('(param $a i64)','(param i64)',1),source.replace('(result i64)','(result i32)',1),source.replace('(param $a i64)','(param $a i32)',1),source.replace('(param $b i64)','(param $a i64)',1),source.replace('(func $main','(func $main (local $x i64)',1),source.replace('local.get $a','local.get 0',1),source.replace('local.get $a','local.set $a',1),source+'(module)',source.replace('(module','(module (memory 1)',1),source.replace('(module','(module (import "evil" "f" (func $f))',1),'(module (func $main (export "main") (result i64) call $next) (func $next (export "next") (result i64) i64.const 42))','(module (func $main (export "main") (result i64) call $main))','(module (func $main (export "main") (param $x i64) (result i64) local.get $x))','(module (func $other (export "other") (result i64) i64.const 42))']
  for i,s in enumerate(malformed+extra):
   f=d/f'bad{i}.wat';f.write_text(s);dst=d/'no.dur';refusal(c,'import-source',f,'--from','wat','--out',dst);assert not dst.exists() and f.read_text()==s;report['negative_refusals']+=1
   if i<len(malformed):
    out=d/'bad.wasm';rr=subprocess.run([node,wabt,f,'-o',out],capture_output=True,timeout=120);assert rr.returncode and not out.exists() and b'error' in rr.stderr.lower(),(i,rr.stderr);report['native_malformed_controls']+=1
  # These are genuine WAT wrapping and semantic divergence, not malformed WAT.
  for i,(body,want) in enumerate((('i64.const 9223372036854775807 i64.const 1 i64.add',MIN),('i64.const -9223372036854775808 i64.const 1 i64.sub',MAX),('i64.const 9223372036854775807 i64.const 2 i64.mul',-2),('i64.const -9223372036854775808 i64.const -1 i64.rem_s',0))):
   wd=d/f'wrap{i}';value,f=native(node,wabt,wd,H%body,[('main',())],False);assert value==[want];report['native_compiles']+=1
   refusal(c,'import-source',f,'--from','wat','--out',d/'no.dur');assert not (d/'no.dur').exists();report['native_wrap_controls']+=1;report['negative_refusals']+=1
  # WebAssembly dynamic wrapping and real native div traps are deliberately
  # outside the representable-witness subset even when the outcome is known.
  for i,body in enumerate(('i64.const 1 i64.const 0 i64.div_s','i64.const -9223372036854775808 i64.const -1 i64.div_s')):
   f=d/f'trap{i}.wat';f.write_text(H%body);wasm=d/f'trap{i}.wasm';invoke(node,wabt,f,'-o',wasm);invoke(node,validator,wasm);report['native_compiles']+=1
   drv=d/'trap.mjs';drv.write_text("import fs from 'node:fs'; import assert from 'node:assert/strict'; const {instance}=await WebAssembly.instantiate(fs.readFileSync(process.argv[2])); assert.throws(()=>instance.exports.main(),WebAssembly.RuntimeError); console.log('native trap');")
   assert invoke(node,drv,wasm)==b'native trap\n';refusal(c,'import-source',f,'--from','wat','--out',d/'no.dur');assert not (d/'no.dur').exists();report['native_trap_controls']+=1;report['negative_refusals']+=1
  f=d/'dynamic.wat';f.write_text('(module (func $inc (export "inc") (param $x i64) (result i64) local.get $x i64.const 1 i64.add) (func $main (export "main") (result i64) i64.const 9223372036854775807 call $inc))')
  vals,_=native(node,wabt,d/'dynamic',f.read_text(),[('main',())],False);assert vals==[MIN];report['native_compiles']+=1;refusal(c,'import-source',f,'--from','wat','--out',d/'no.dur');assert not (d/'no.dur').exists();report['native_wrap_controls']+=1;report['negative_refusals']+=1
  f=d/'wrong.wasm';f.write_text(source);refusal(c,'import-source',f,'--from','wat','--out',d/'no.dur');assert not (d/'no.dur').exists();report['negative_refusals']+=1
 assert digest(c)==report['candidate_sha256'] and digest(b)==report['baseline_sha256'] and digest(dur)==report['dur_cli_sha256'] and digest(wabt)==report['wat2wasm_sha256']
 report['mutant_changes_per_route']=sum(oracle(n,a,False)!=oracle(n,a,True) for n,a in rows);assert report['mutant_changes_per_route']>0;print(json.dumps(report,indent=2))
if __name__=='__main__':main()
