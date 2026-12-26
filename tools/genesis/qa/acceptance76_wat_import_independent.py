#!/usr/bin/env python3
"""Independent flat WAT i64 source import, actual WABT and Node WebAssembly finite checks."""
import argparse,collections,hashlib,itertools,json,random,subprocess,tempfile
from pathlib import Path
import acceptance32 as a
from acceptance46_registry import snap
from acceptance53_js_independent import exact_capability_append
MIN=-(1<<63);MAX=(1<<63)-1
SOURCE="""(module
 (func $blend (export "blend") (param $a i64) (param $b i64) (result i64)
    local.get $a local.get $b i64.xor i64.const 7 i64.and)
 (func $prior (export "prior") (param $a i64) (param $b i64) (result i64)
    local.get $a local.get $b call $blend local.get $a i64.or)
 (func $exact (export "exact") (result i64)
    i64.const -7 i64.const 3 i64.div_s i64.const -7 i64.const 3 i64.rem_s i64.xor)
 (func $minval (export "minval") (result i64)
    i64.const -9223372036854775808 i64.const 0 i64.add)
 (func $main (export "main") (result i64)
    i64.const 42 i64.const 19 call $blend)
)
"""
DRIVER="""import fs from 'node:fs'; import assert from 'node:assert/strict';
const raw=fs.readFileSync(process.argv[2]); assert(WebAssembly.validate(raw));
const module=await WebAssembly.compile(raw); assert.deepEqual(WebAssembly.Module.imports(module),[]);
const d=(await WebAssembly.instantiate(module)).exports;
const generated=process.argv[4]==='generated';
for (const row of JSON.parse(fs.readFileSync(process.argv[3],'utf8'))){
 const f=d[(generated?'dur_fn_':'')+row[0]];
 assert.equal(typeof f,'function'); const x=f(...row[1].map(BigInt));
 assert.equal(typeof x,'bigint'); if(generated) assert.equal(d.dur_last_trap(),0);
 console.log(x.toString());
}
"""
def oracle(n,args,mut):
 def blend(a,b):return ((a|b)if mut else (a^b))&7
 if n=='blend':return blend(*args)
 if n=='prior':return blend(*args)|args[0]
 if n=='exact':return 1
 if n=='minval':return MIN
 if n=='main':return blend(42,19)
 raise AssertionError(n)
def digest(f):
 with f.open('rb')as raw:return hashlib.file_digest(raw,'sha256').hexdigest()
def qualify(exe,dur,ref,node,wat2wasm,validate,archive,reference_supports_wat_import=False,allow_terminal_branch_loans_delta=False,allow_project_dependency_activation_delta=False,allow_project_source_import_rust_delta=False,allow_project_dependency_resolution_delta=False,allow_project_source_import_c_delta=False,allow_project_dependency_graph_resolution_delta=False,allow_project_python_delta=False,allow_project_dependency_graph_lock_delta=False,allow_project_python_trinity_delta=False,allow_package_metadata_delta=False,allow_python_project_source_import_delta=False,allow_registry_metadata_delta=False,allow_project_javascript_delta=False,allow_project_typescript_delta=False,allow_typescript_project_source_import_delta=False,allow_multi_static_traits_delta=False,allow_javascript_project_source_import_delta=False,allow_static_trait_defaults_delta=False,allow_generic_static_trait_delta=False,allow_project_cpp_delta=False,allow_project_cpp_trinity_delta=False,allow_generic_receiver_chains_delta=False,allow_cpp_project_source_import_delta=False,allow_nonterminal_branch_loans_delta=False,allow_project_kotlin_delta=False,allow_shadowed_scalar_loans_delta=False):
 toolpins={archive:'a10d4f4b15b91de8ab2ccb4700ef12185736f0bc96ee809e53ab17f7ea743fd2',wat2wasm:'03a9d82d25f372d735eb8c8a27373012d3e7a072a4258f3f5a3a4bd004e4a703',validate:'ebf60c773058e955401dab4bb12a7413e3483091266f8a94bab7120446c62098'}
 assert all(digest(f)==h for f,h in toolpins.items());pins=[digest(f)for f in(exe,dur,ref,node)];node_version=subprocess.check_output([node,'--version']).decode().strip()
 counts=collections.Counter();rng=random.Random(76117);edges=[MIN,MIN+1,-9007199254740993,-64,-1,0,1,7,63,64,9007199254740993,MAX]+[rng.randint(MIN,MAX)for _ in range(7)];rows=[(n,t)for n in ('blend','prior')for t in itertools.product(edges,repeat=2)]+[(n,())for n in ('exact','minval','main')]
 with tempfile.TemporaryDirectory()as td:
  root=Path(td);driver=root/'driver.mjs';driver.write_text(DRIVER);data=root/'rows.json';data.write_text(json.dumps([[n,list(map(str,args))]for n,args in rows]))
  def call(b,*args,reject=False):
   p=subprocess.run([b,'typed',*args],cwd=root,capture_output=True,timeout=60)
   if reject:assert p.returncode and not p.stdout and p.stderr,(args,p.returncode,p.stdout,p.stderr)
   else:assert not p.returncode and not p.stderr,(args,p.returncode,p.stdout,p.stderr)
   return p.stdout
  def compile_wat(source,out,reject=False):
   p=subprocess.run([wat2wasm,source,'-o',out],capture_output=True,timeout=60,cwd=root)
   if reject:assert p.returncode and not out.exists();return p.stdout+p.stderr
   assert not p.returncode and not p.stderr,(p.stdout,p.stderr)
   p=subprocess.run([validate,out],capture_output=True,timeout=60,cwd=root);assert not p.returncode and not p.stderr,(p.stdout,p.stderr)
  expected,_=exact_capability_append(call(ref,'capabilities'),None,allow_wat_import_delta=not reference_supports_wat_import,allow_terminal_branch_loans_delta=allow_terminal_branch_loans_delta,allow_project_dependency_activation_delta=allow_project_dependency_activation_delta,allow_project_source_import_rust_delta=allow_project_source_import_rust_delta,allow_project_dependency_resolution_delta=allow_project_dependency_resolution_delta,allow_project_source_import_c_delta=allow_project_source_import_c_delta,allow_project_dependency_graph_resolution_delta=allow_project_dependency_graph_resolution_delta,allow_project_python_delta=allow_project_python_delta,allow_project_dependency_graph_lock_delta=allow_project_dependency_graph_lock_delta,allow_project_python_trinity_delta=allow_project_python_trinity_delta,allow_package_metadata_delta=allow_package_metadata_delta,allow_python_project_source_import_delta=allow_python_project_source_import_delta,allow_registry_metadata_delta=allow_registry_metadata_delta,allow_project_javascript_delta=allow_project_javascript_delta,allow_project_typescript_delta=allow_project_typescript_delta,allow_typescript_project_source_import_delta=allow_typescript_project_source_import_delta,allow_multi_static_traits_delta=allow_multi_static_traits_delta,allow_javascript_project_source_import_delta=allow_javascript_project_source_import_delta,allow_static_trait_defaults_delta=allow_static_trait_defaults_delta,allow_generic_static_trait_delta=allow_generic_static_trait_delta,allow_project_cpp_delta=allow_project_cpp_delta,allow_project_cpp_trinity_delta=allow_project_cpp_trinity_delta,allow_generic_receiver_chains_delta=allow_generic_receiver_chains_delta,allow_cpp_project_source_import_delta=allow_cpp_project_source_import_delta,allow_nonterminal_branch_loans_delta=allow_nonterminal_branch_loans_delta,allow_project_kotlin_delta=allow_project_kotlin_delta,allow_shadowed_scalar_loans_delta=allow_shadowed_scalar_loans_delta)
  assert call(exe,'capabilities')==call(dur,'capabilities')==expected
  for mut in (False,True):
   wd=root/str(mut);wd.mkdir();f=wd/'Original.wat';f.write_text(SOURCE.replace('i64.xor i64.const 7','i64.or i64.const 7')if mut else SOURCE);before=snap(wd);out=wd/'imported.dur'
   if reference_supports_wat_import:prior=call(ref,'import-source',f,'--from','wat')
   else:call(ref,'import-source',f,'--from','wat','--out',out,reject=True);counts['prior_refused']+=1
   assert snap(wd)==before
   source=call(exe,'import-source',f,'--from','wat');assert call(dur,'import-source',f,'--from','webassembly')==call(exe,'import-source',f,'--from','webassembly')==source
   if reference_supports_wat_import:assert source==prior;counts['prior_source_exact']+=1
   out.write_bytes(source);wire=wd/'source.durir';wire.write_bytes(call(exe,'ir',out));assert call(dur,'ir',out)==wire.read_bytes()==call(exe,'ir',wire)
   if reference_supports_wat_import:assert call(ref,'ir',out)==wire.read_bytes();counts['prior_wire_exact']+=1
   recovered=wd/'recovered.dur';recovered.write_bytes(call(exe,'recover',wire));assert a.structural(call(exe,'ir',recovered))==a.structural(wire.read_bytes())
   want=[oracle(n,p,mut)for n,p in rows]
   def check(k,v):
    assert len(v)==len(want)and all(a.same(x,y)for x,y in zip(v,want)),(k,[(x,y)for x,y in zip(v,want)if not a.same(x,y)][:5]);counts[('mutant_'if mut else 'original_')+k]+=len(v)
    if mut:counts['expected_changes']+=sum(oracle(n,p,False)!=w for(n,p),w in zip(rows,want))
   for b,p in ((exe,out),(exe,wire),(exe,recovered),(dur,wire)):check('vm',[a.value(a.vm(b,p,a.Case(n,args,w)))for (n,args),w in zip(rows,want)])
   g=wd/'Generated.wat';g.write_bytes(call(exe,'convert',wire,'--to','wat'))
   for generated,path in ((False,f),(True,g)):
    wasm=wd/('generated.wasm'if generated else 'original.wasm');compile_wat(path,wasm);counts['actual_wabt_compiles_validate']+=1
    p=subprocess.run([node,driver,wasm,data,'generated'if generated else 'original'],text=True,capture_output=True,timeout=60);assert not p.returncode and not p.stderr,(p.stdout[:200],p.stderr)
    check('native_generated_wasm'if generated else 'native_original_wasm',[int(x)for x in p.stdout.splitlines()])
   for args in (('import-source',g,'--from','wat'),('import',g,'--from','wat','--ir',wire)):
    before=snap(wd);call(exe,*args,'--out',wd/'absent.dur',reject=True);assert snap(wd)==before;counts['no_metadata_or_wrapper_import']+=1
  invalid=[
   '(module (func $f (export "f") (result i64) local.get $unknown))',
   '(module (func $f (export "f") (result i64) i64.const 1 i64.const 2))',
   '(module (func $f (export "f") (result i64) i32.const 1))']
  for i,s in enumerate(invalid):
   f=root/f'Invalid{i}.wat';f.write_text(s);msg=compile_wat(f,root/f'invalid{i}.wasm',reject=True);assert b'error:'in msg,msg
   before=snap(root)
   for b in (exe,dur):call(b,'import-source',f,'--from','wat','--out',root/'absent.dur',reject=True);assert snap(root)==before;counts['actual_native_invalid_refused_no_write']+=1
  controls=[
   ('(module (func $f (export "f") (param $a i64) (result i64) local.get $a i64.const 1 i64.add))','(9223372036854775807n)',str(MIN),'dynamic_wrap'),
   ('(module (func $f (export "f") (result i64) i64.const 9223372036854775807 i64.const 1 i64.add))','()',str(MIN),'static_wrap'),
   ('(module (func $f (export "f") (result i64) i64.const -9223372036854775808 i64.const -1 i64.rem_s))','()','0','rem_min_divergence'),
   ('(module (func $f (export "f") (result i64) i64.const -9223372036854775808 i64.const -1 i64.div_s))','()','trap','native_div_trap')]
  for i,(s,args,want,label)in enumerate(controls):
   f=root/f'Control{i}.wat';f.write_text(s);wasm=root/f'Control{i}.wasm';compile_wat(f,wasm);script=root/'control.mjs';script.write_text('import fs from "node:fs";const d=(await WebAssembly.instantiate(fs.readFileSync(process.argv[2]))).instance.exports;try{console.log(d.f'+args+'.toString());}catch(e){if(!(e instanceof WebAssembly.RuntimeError))throw e;console.log("trap");}')
   p=subprocess.run([node,script,wasm],text=True,capture_output=True,timeout=60);assert not p.returncode and not p.stderr and p.stdout.strip()==want,p
   before=snap(root)
   for b in (exe,dur):call(b,'import-source',f,'--from','wat','--out',root/'absent.dur',reject=True);assert snap(root)==before;counts['actual_'+label+'_refused_no_write']+=1
  bad=['(module (func $f (export "f") (param $x i64) (result i64) local.get $x i64.const 1 i64.shl))','(module (memory 1) (func $f (export "f") (result i64) i64.const 42))','(module (func $f (export "f") (result i64) (local $x i64) i64.const 42 local.set $x local.get $x))','(module (func $f (export "other") (result i64) i64.const 42))','(module (func $f (result i64) i64.const 42))','(module (func $a (export "a") (result i64) call $b) (func $b (export "b") (result i64) i64.const 42))']
  for i,s in enumerate(bad):
   f=root/f'Bad{i}.wat';f.write_text(s);before=snap(root)
   for b in (exe,dur):call(b,'import-source',f,'--from','wat','--out',root/'absent.dur',reject=True);assert snap(root)==before;counts['unsupported_no_write']+=1
 assert [digest(f)for f in(exe,dur,ref,node)]==pins and all(digest(f)==h for f,h in toolpins.items())
 return dict(candidate_sha256=pins[0],dur_sha256=pins[1],reference_sha256=pins[2],node_sha256=pins[3],node_version=node_version,tool_sha256={f.name:h for f,h in toolpins.items()},counts=dict(counts),proof=False,unexpected=0)
if __name__=='__main__':
 p=argparse.ArgumentParser()
 for n in ('dur','genesis','reference','node','wat2wasm','validate','archive','report'):p.add_argument('--'+n,type=Path,required=True)
 p.add_argument('--allow-terminal-branch-loans-delta',action='store_true');p.add_argument('--allow-project-dependency-activation-delta',action='store_true');p.add_argument('--allow-project-source-import-rust-delta',action='store_true');p.add_argument('--allow-project-dependency-resolution-delta',action='store_true');p.add_argument('--reference-supports-wat-import',action='store_true');p.add_argument('--allow-project-source-import-c-delta',action='store_true');p.add_argument('--allow-project-dependency-graph-resolution-delta',action='store_true');p.add_argument('--allow-project-python-delta',action='store_true');p.add_argument('--allow-project-dependency-graph-lock-delta',action='store_true');p.add_argument("--allow-project-python-trinity-delta",action="store_true");p.add_argument("--allow-package-metadata-delta",action="store_true");p.add_argument("--allow-python-project-source-import-delta",action="store_true");p.add_argument("--allow-registry-metadata-delta",action="store_true");p.add_argument("--allow-project-javascript-delta",action="store_true");p.add_argument("--allow-project-typescript-delta",action="store_true");p.add_argument("--allow-typescript-project-source-import-delta",action="store_true");p.add_argument("--allow-multi-static-traits-delta",action="store_true");p.add_argument("--allow-javascript-project-source-import-delta",action="store_true");p.add_argument("--allow-static-trait-defaults-delta",action="store_true");p.add_argument("--allow-generic-static-trait-delta",action="store_true");p.add_argument("--allow-project-cpp-delta",action="store_true");p.add_argument("--allow-project-cpp-trinity-delta",action="store_true");p.add_argument("--allow-generic-receiver-chains-delta",action="store_true");p.add_argument("--allow-cpp-project-source-import-delta",action="store_true");p.add_argument("--allow-nonterminal-branch-loans-delta",action="store_true");p.add_argument("--allow-project-kotlin-delta",action="store_true");p.add_argument("--allow-shadowed-scalar-loans-delta",action="store_true");u=p.parse_args();u.report.write_text(json.dumps(qualify(u.genesis.resolve(),u.dur.resolve(),u.reference.resolve(),u.node.resolve(),u.wat2wasm.resolve(),u.validate.resolve(),u.archive.resolve(),u.reference_supports_wat_import,u.allow_terminal_branch_loans_delta,u.allow_project_dependency_activation_delta,u.allow_project_source_import_rust_delta,u.allow_project_dependency_resolution_delta,u.allow_project_source_import_c_delta,u.allow_project_dependency_graph_resolution_delta,u.allow_project_python_delta,u.allow_project_dependency_graph_lock_delta,allow_project_python_trinity_delta=u.allow_project_python_trinity_delta,allow_package_metadata_delta=u.allow_package_metadata_delta,allow_python_project_source_import_delta=u.allow_python_project_source_import_delta,allow_registry_metadata_delta=u.allow_registry_metadata_delta,allow_project_javascript_delta=u.allow_project_javascript_delta,allow_project_typescript_delta=u.allow_project_typescript_delta,allow_typescript_project_source_import_delta=u.allow_typescript_project_source_import_delta,allow_multi_static_traits_delta=u.allow_multi_static_traits_delta,allow_javascript_project_source_import_delta=u.allow_javascript_project_source_import_delta,allow_static_trait_defaults_delta=u.allow_static_trait_defaults_delta,allow_generic_static_trait_delta=u.allow_generic_static_trait_delta,allow_project_cpp_delta=u.allow_project_cpp_delta,allow_project_cpp_trinity_delta=u.allow_project_cpp_trinity_delta,allow_generic_receiver_chains_delta=u.allow_generic_receiver_chains_delta,allow_cpp_project_source_import_delta=u.allow_cpp_project_source_import_delta,allow_nonterminal_branch_loans_delta=u.allow_nonterminal_branch_loans_delta,allow_project_kotlin_delta=u.allow_project_kotlin_delta,allow_shadowed_scalar_loans_delta=u.allow_shadowed_scalar_loans_delta),indent=2)+'\n')
