#!/usr/bin/env python3
"""Independent pinned multi-unit Rust library source import, actual rustc rlib and linked driver."""
import argparse,collections,hashlib,itertools,json,random,subprocess,tempfile
from pathlib import Path
import acceptance32 as a
from acceptance46_registry import snap
from acceptance53_js_independent import exact_capability_append
MIN=-(1<<63);MAX=(1<<63)-1
SOURCES={'alpha.rs':'pub fn first(a: i64) -> i64 { return second(a,true); }\n','beta.rs':'pub fn second(a: i64,b: bool) -> i64 { if b { return a ^ 3i64; } else { return a | 7i64; } }\npub fn back(a: i64) -> i64 { return first(a); }\npub fn positive(a: i64) -> bool { return a > 0i64; }\n','lib.rs':'include!("alpha.rs");\ninclude!("beta.rs");\npub fn main() -> i64 { return back(41i64); }\n'}
def digest(f):
 with f.open('rb')as raw:return hashlib.file_digest(raw,'sha256').hexdigest()
def manifest(root,order=('alpha.rs','beta.rs'),entry='lib.rs',crate='durproject'):
 return ('RUSTSOURCEPROJECT 1\nname importqa\nversion 0.1.0\ncrate '+crate+'\nentry '+entry+' '+digest(root/entry)+'\n'+''.join('module '+n+' '+digest(root/n)+'\n'for n in order)).encode()
def oracle(n,v,mut):
 if n in ('first','back'):return v[0]|3 if mut else v[0]^3
 if n=='second':return oracle('first',(v[0],),mut)if v[1]else v[0]|7
 if n=='positive':return v[0]>0
 if n=='main':return 43 if mut else 42
 raise AssertionError(n)
def qualify(exe,dur,ref,rustc,allow_wat_import_delta=False,reference_supports_project_source_import_rust=False,allow_project_dependency_resolution_delta=False,allow_project_source_import_c_delta=False,allow_project_dependency_graph_resolution_delta=False,allow_project_python_delta=False,allow_project_dependency_graph_lock_delta=False,allow_project_python_trinity_delta=False,allow_package_metadata_delta=False,allow_python_project_source_import_delta=False,allow_registry_metadata_delta=False,allow_project_javascript_delta=False,allow_project_typescript_delta=False,allow_typescript_project_source_import_delta=False,allow_multi_static_traits_delta=False,allow_javascript_project_source_import_delta=False,allow_static_trait_defaults_delta=False,allow_generic_static_trait_delta=False,allow_project_cpp_delta=False,allow_project_cpp_trinity_delta=False,allow_generic_receiver_chains_delta=False,allow_cpp_project_source_import_delta=False,allow_nonterminal_branch_loans_delta=False,allow_project_kotlin_delta=False,allow_shadowed_scalar_loans_delta=False):
 counts=collections.Counter();rng=random.Random(77181);pins=[digest(x)for x in(exe,dur,ref,rustc)];edges=[MIN,MIN+1,-9007199254740993,-64,-3,-2,-1,0,1,2,3,7,63,64,9007199254740993,MAX-1,MAX]+[rng.randint(MIN,MAX)for _ in range(32)];rows=[(n,(x,))for n in ('first','back','positive')for x in edges]+[('second',(x,b))for x,b in itertools.product(edges,(False,True))]+[('main',())]
 with tempfile.TemporaryDirectory()as td:
  root=Path(td)
  def call(b,*args,reject=False):
   p=subprocess.run([b,'typed',*map(str,args)],cwd=root,capture_output=True,timeout=60)
   if reject:assert p.returncode and not p.stdout and p.stderr,(args,p.returncode,p.stdout,p.stderr)
   else:assert not p.returncode and not p.stderr,(args,p.returncode,p.stdout,p.stderr)
   return p.stdout
  expected,_=exact_capability_append(call(ref,'capabilities'),None,allow_wat_import_delta=allow_wat_import_delta,allow_project_source_import_rust_delta=not reference_supports_project_source_import_rust,allow_project_dependency_resolution_delta=allow_project_dependency_resolution_delta,allow_project_source_import_c_delta=allow_project_source_import_c_delta,allow_project_dependency_graph_resolution_delta=allow_project_dependency_graph_resolution_delta,allow_project_python_delta=allow_project_python_delta,allow_project_dependency_graph_lock_delta=allow_project_dependency_graph_lock_delta,allow_project_python_trinity_delta=allow_project_python_trinity_delta,allow_package_metadata_delta=allow_package_metadata_delta,allow_python_project_source_import_delta=allow_python_project_source_import_delta,allow_registry_metadata_delta=allow_registry_metadata_delta,allow_project_javascript_delta=allow_project_javascript_delta,allow_project_typescript_delta=allow_project_typescript_delta,allow_typescript_project_source_import_delta=allow_typescript_project_source_import_delta,allow_multi_static_traits_delta=allow_multi_static_traits_delta,allow_javascript_project_source_import_delta=allow_javascript_project_source_import_delta,allow_static_trait_defaults_delta=allow_static_trait_defaults_delta,allow_generic_static_trait_delta=allow_generic_static_trait_delta,allow_project_cpp_delta=allow_project_cpp_delta,allow_project_cpp_trinity_delta=allow_project_cpp_trinity_delta,allow_generic_receiver_chains_delta=allow_generic_receiver_chains_delta,allow_cpp_project_source_import_delta=allow_cpp_project_source_import_delta,allow_nonterminal_branch_loans_delta=allow_nonterminal_branch_loans_delta,allow_project_kotlin_delta=allow_project_kotlin_delta,allow_shadowed_scalar_loans_delta=allow_shadowed_scalar_loans_delta)
  assert call(exe,'capabilities')==call(dur,'capabilities')==expected
  for mut in (False,True):
   src=root/('source'+str(mut));src.mkdir();inputs=dict(SOURCES)
   if mut:inputs['beta.rs']=inputs['beta.rs'].replace('a ^ 3i64','a | 3i64')
   for name,text in inputs.items():(src/name).write_text(text)
   mf=src/'rust.import';mf.write_bytes(manifest(src));pin=digest(mf);frozen=snap(src);wants=[oracle(n,p,mut)for n,p in rows];changed=sum(oracle(n,p,False)!=w for(n,p),w in zip(rows,wants));assert bool(changed)==mut
   for b in (exe,dur):
    out=root/('output'+str(mut)+b.name);args=['project','import-source',src,'--from','rust','--manifest-sha256',pin,'--into',out]
    if reference_supports_project_source_import_rust:
     prior_dir=root/(out.name+'-old');prior_report=call(ref,*args[:-1],prior_dir);assert snap(src)==frozen
    else:call(ref,*args,reject=True);assert not out.exists()and snap(src)==frozen;counts['prior_project_import_refused']+=1
    r=call(b,*args);d=json.loads(r)
    if reference_supports_project_source_import_rust:assert r==prior_report and {f.name:f.read_bytes()for f in out.iterdir()}=={f.name:f.read_bytes()for f in prior_dir.iterdir()};counts['prior_project_source_import_rust_exact']+=1
    assert d['profile']=='genesis-typed-rust-project-source-import-v1'and d['project']=='importqa'and d['version']=='0.1.0'and d['source_language']=='rust'and d['crate']=='durproject'and d['manifest_format']==3 and d['source_manifest_sha256']==pin and d['exact_source_membership']is True and d['source_only']is True and d['locked']is True and d['executed']is False and d['proof']is False
    assert set(f.name for f in out.iterdir())=={'lib.dur','alpha.dur','beta.dur','dur.project','dur.lock','project.durir'}
    assert d['dur_manifest_sha256']==digest(out/'dur.project')and d['dur_lock_sha256']==digest(out/'dur.lock')and d['dur_ir_sha256']==digest(out/'project.durir')
    assert (out/'dur.project').read_bytes()==b'DURPROJECT 3\nname importqa\nversion 0.1.0\nprofile typed\nentry lib.dur\nmodule alpha.dur\nmodule beta.dur\n'
    expected_rows=[{'source':n,'source_sha256':digest(src/n),'output':n[:-3]+'.dur','output_sha256':digest(out/(n[:-3]+'.dur'))}for n in ('lib.rs','alpha.rs','beta.rs')];assert d['source_units']==expected_rows;counts['source_pin_and_mapping_exact']+=3
    assert snap(src)==frozen;before=snap(out);verifyargs=['project','verify',out,'--lock-sha256',d['dur_lock_sha256'],'--budget','100'];assert call(b,*verifyargs)==call(ref,*verifyargs)and snap(out)==before;counts['locked_project_verified']+=1
    twin=root/(out.name+'-twin');assert call(b,*args[:-1],twin)==r and {f.name:f.read_bytes()for f in twin.iterdir()}=={f.name:f.read_bytes()for f in out.iterdir()};counts['deterministic_exact']+=1
    before=snap(root);call(b,*args,reject=True);assert snap(root)==before;counts['no_clobber']+=1
    values=[a.value(a.vm(b,out/'project.durir',a.Case(n,p,w)))for (n,p),w in zip(rows,wants)]
    assert len(values)==len(wants)and all(a.same(x,y)for x,y in zip(values,wants));counts['mutant_vm'if mut else 'original_vm']+=len(values)
    if mut:counts['expected_changes']+=changed
   native=root/('native'+str(mut));native.mkdir()
   # Genuine library crate from exact original file contents, not merged or rewritten.
   for name,text in inputs.items():(native/name).write_text(text)
   driver=native/'driver.rs';driver.write_text('fn main(){\n'+''.join('println!("{}",durproject::'+n+'('+','.join(str(v).lower()if type(v)is bool else str(v)+'i64'for v in p)+'));\n'for n,p in rows)+'}\n')
   for opt,overflow in (('0','yes'),('2','no')):
    lib=native/'libdurproject.rlib';binary=native/'driver';p=subprocess.run([rustc,'--edition=2021','--crate-name','durproject','--crate-type','rlib','-C','opt-level='+opt,'-C','overflow-checks='+overflow,native/'lib.rs','-o',lib],capture_output=True,timeout=60);assert not p.returncode,(p.stdout,p.stderr)
    p=subprocess.run([rustc,'--edition=2021','-C','opt-level='+opt,'--extern','durproject='+str(lib),driver,'-o',binary],capture_output=True,timeout=60);assert not p.returncode,(p.stdout,p.stderr);raw=subprocess.check_output([binary],text=True,timeout=30).splitlines();obs=[v=='true'if v in ('true','false')else int(v)for v in raw];assert len(obs)==len(wants)and all(a.same(x,y)for x,y in zip(obs,wants));counts['mutant_native_original_rust'if mut else 'original_native_original_rust']+=len(obs);counts['actual_rlib_and_driver_build']+=1
    if mut:counts['expected_changes']+=changed
  src=root/'adversarial';src.mkdir()
  def reset():
   for f in src.iterdir():
    if f.is_dir()and not f.is_symlink():f.rmdir()
    else:f.unlink()
   for n,text in SOURCES.items():(src/n).write_text(text)
   (src/'rust.import').write_bytes(manifest(src))
  reset();mf=src/'rust.import';out=root/'refused';base_pin=digest(mf)
  def refuse(label,pin=None,dest=None,source=None):
   args=['project','import-source',source or src,'--from','rust','--manifest-sha256',pin or digest(mf),'--into',dest or out];before=snap(root)
   for b in (exe,dur):call(b,*args,reject=True);assert snap(root)==before;counts[label]+=1
  refuse('wrong_manifest_pin_no_write','0'*64);refuse('uppercase_pin_no_write',base_pin.upper());refuse('inside_source_output_no_write',dest=src/'nested')
  out.mkdir();(out/'marker').write_text('retain');refuse('existing_target_no_write');(out/'marker').unlink();out.rmdir()
  (src/'beta.rs').write_text(SOURCES['beta.rs'].replace('a ^ 3i64','a | 3i64'));refuse('same_size_old_source_hash_no_write',base_pin);reset()
  for extra in ('Cargo.toml','Cargo.lock','extra.rs'):
   (src/extra).write_text('extra');refuse('extra_source_member_no_write');reset()
  (src/'extra').mkdir();refuse('extra_source_directory_no_write');reset()
  (src/'beta.rs').unlink();refuse('missing_source_member_no_write');reset()
  backing=root/'backing';backing.write_text(SOURCES['alpha.rs']);(src/'alpha.rs').unlink();(src/'alpha.rs').symlink_to(backing);refuse('symlink_source_no_write');reset()
  manifest_copy=root/'manifestcopy';manifest_copy.write_bytes(mf.read_bytes());mf.unlink();mf.symlink_to(manifest_copy);refuse('symlink_manifest_no_write',base_pin);reset()
  alias=root/'sourcealias';alias.symlink_to(src,target_is_directory=True);refuse('symlink_source_root_no_write',source=alias);alias.unlink()
  for order in (('beta.rs','alpha.rs'),('alpha.rs','alpha.rs')):
   mf.write_bytes(manifest(src,order=order));refuse('noncanonical_manifest_no_write');reset()
  mf.write_bytes(manifest(src,crate='other'));refuse('wrong_crate_manifest_no_write');reset()
  for text in (SOURCES['lib.rs'].replace('include!("alpha.rs");\ninclude!("beta.rs");','include!("beta.rs");\ninclude!("alpha.rs");'),SOURCES['lib.rs'].replace('include!("beta.rs");','include!("../beta.rs");'),SOURCES['lib.rs'].replace('include!("beta.rs");','include!("alpha.rs");'),SOURCES['lib.rs']+'include!("alpha.rs");\n'):
   (src/'lib.rs').write_text(text);mf.write_bytes(manifest(src));refuse('repinned_noncanonical_include_no_write');reset()
  for text in ('pub fn first(a: i64)->i64 { return a+1i64; }','pub fn first(a: i64)->i64 { return first(a); }','fn first(a:i64)->i64 {return a;}','pub fn first(a:i64)->i64 {return a;}\npub fn positive(a:i64)->bool{return true;}','use std::io;\n'+SOURCES['alpha.rs']):
   (src/'alpha.rs').write_text(text);mf.write_bytes(manifest(src));refuse('repinned_unsupported_source_no_write');reset()
 assert [digest(x)for x in(exe,dur,ref,rustc)]==pins
 return dict(candidate_sha256=pins[0],dur_sha256=pins[1],reference_sha256=pins[2],rustc_sha256=pins[3],counts=dict(counts),proof=False,unexpected=0)
if __name__=='__main__':
 p=argparse.ArgumentParser()
 for n in ('dur','genesis','reference','rustc','report'):p.add_argument('--'+n,type=Path,required=True)
 p.add_argument('--allow-wat-import-delta',action='store_true');p.add_argument('--allow-project-dependency-resolution-delta',action='store_true');p.add_argument('--reference-supports-project-source-import-rust',action='store_true');p.add_argument('--allow-project-source-import-c-delta',action='store_true');p.add_argument('--allow-project-dependency-graph-resolution-delta',action='store_true');p.add_argument('--allow-project-python-delta',action='store_true');p.add_argument('--allow-project-dependency-graph-lock-delta',action='store_true');p.add_argument("--allow-project-python-trinity-delta",action="store_true");p.add_argument("--allow-package-metadata-delta",action="store_true");p.add_argument("--allow-python-project-source-import-delta",action="store_true");p.add_argument("--allow-registry-metadata-delta",action="store_true");p.add_argument("--allow-project-javascript-delta",action="store_true");p.add_argument("--allow-project-typescript-delta",action="store_true");p.add_argument("--allow-typescript-project-source-import-delta",action="store_true");p.add_argument("--allow-multi-static-traits-delta",action="store_true");p.add_argument("--allow-javascript-project-source-import-delta",action="store_true");p.add_argument("--allow-static-trait-defaults-delta",action="store_true");p.add_argument("--allow-generic-static-trait-delta",action="store_true");p.add_argument("--allow-project-cpp-delta",action="store_true");p.add_argument("--allow-project-cpp-trinity-delta",action="store_true");p.add_argument("--allow-generic-receiver-chains-delta",action="store_true");p.add_argument("--allow-cpp-project-source-import-delta",action="store_true");p.add_argument("--allow-nonterminal-branch-loans-delta",action="store_true");p.add_argument("--allow-project-kotlin-delta",action="store_true");p.add_argument("--allow-shadowed-scalar-loans-delta",action="store_true");u=p.parse_args();u.report.write_text(json.dumps(qualify(u.genesis.resolve(),u.dur.resolve(),u.reference.resolve(),u.rustc.resolve(),u.allow_wat_import_delta,u.reference_supports_project_source_import_rust,u.allow_project_dependency_resolution_delta,u.allow_project_source_import_c_delta,u.allow_project_dependency_graph_resolution_delta,u.allow_project_python_delta,u.allow_project_dependency_graph_lock_delta,allow_project_python_trinity_delta=u.allow_project_python_trinity_delta,allow_package_metadata_delta=u.allow_package_metadata_delta,allow_python_project_source_import_delta=u.allow_python_project_source_import_delta,allow_registry_metadata_delta=u.allow_registry_metadata_delta,allow_project_javascript_delta=u.allow_project_javascript_delta,allow_project_typescript_delta=u.allow_project_typescript_delta,allow_typescript_project_source_import_delta=u.allow_typescript_project_source_import_delta,allow_multi_static_traits_delta=u.allow_multi_static_traits_delta,allow_javascript_project_source_import_delta=u.allow_javascript_project_source_import_delta,allow_static_trait_defaults_delta=u.allow_static_trait_defaults_delta,allow_generic_static_trait_delta=u.allow_generic_static_trait_delta,allow_project_cpp_delta=u.allow_project_cpp_delta,allow_project_cpp_trinity_delta=u.allow_project_cpp_trinity_delta,allow_generic_receiver_chains_delta=u.allow_generic_receiver_chains_delta,allow_cpp_project_source_import_delta=u.allow_cpp_project_source_import_delta,allow_nonterminal_branch_loans_delta=u.allow_nonterminal_branch_loans_delta,allow_project_kotlin_delta=u.allow_project_kotlin_delta,allow_shadowed_scalar_loans_delta=u.allow_shadowed_scalar_loans_delta),indent=2)+'\n')
