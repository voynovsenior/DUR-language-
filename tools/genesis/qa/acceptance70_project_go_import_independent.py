#!/usr/bin/env python3
"""Independent pinned flat Go source manifest import to locked DURPROJECT3; no authentication/proof claim."""
import argparse,collections,hashlib,itertools,json,os,random,subprocess,tempfile
from pathlib import Path
import acceptance32 as a
from acceptance46_registry import snap
from acceptance53_js_independent import exact_capability_append
MIN=-(1<<63);MAX=(1<<63)-1
SOURCES={'alpha.go':'package durproject\nfunc first(a int64) int64 { return a ^ 3 }\n','beta.go':'package durproject\nfunc second(a int64,b bool) int64 { if b { return first(a) } else { return a | 7 } }\nfunc positive(a int64) bool { return a > 0 }\n','main.go':'package durproject\nfunc main() int64 { return second(41,true) }\n'}
def digest(f):return hashlib.sha256(f.read_bytes()).hexdigest()
def manifest(root,order=('alpha.go','beta.go'),entry='main.go',pkg='durproject'):
 return ('GOSOURCEPROJECT 1\nname importqa\nversion 0.1.0\npackage '+pkg+'\nentry '+entry+' '+digest(root/entry)+'\n'+''.join('module '+n+' '+digest(root/n)+'\n'for n in order)).encode()
def oracle(n,v,mut):
 if n=='first':return v[0]|3 if mut else v[0]^3
 if n=='second':return oracle('first',(v[0],),mut)if v[1]else v[0]|7
 if n=='positive':return v[0]>0
 if n=='main':return 43 if mut else 42
 raise AssertionError(n)
def qualify(exe,dur,ref,go,skip_native=False,allow_lexical_blocks_delta=False,reference_supports_project_source_import=False,allow_checked_array_get_delta=False,allow_kotlin_import_delta=False,allow_guarded_dynamic_range_delta=False,allow_csharp_import_delta=False,allow_local_scalar_loans_delta=False,allow_swift_import_delta=False,allow_local_shared_reborrows_delta=False,allow_zig_import_delta=False,allow_scoped_scalar_loans_delta=False,allow_cpp_import_delta=False,allow_project_dependency_intent_delta=False,allow_terminal_branch_loans_delta=False,allow_wat_import_delta=False,allow_project_dependency_activation_delta=False,allow_project_source_import_rust_delta=False,allow_project_dependency_resolution_delta=False,allow_project_source_import_c_delta=False,allow_project_dependency_graph_resolution_delta=False,allow_project_python_delta=False,allow_project_dependency_graph_lock_delta=False,allow_project_python_trinity_delta=False,allow_package_metadata_delta=False,allow_python_project_source_import_delta=False,allow_registry_metadata_delta=False,allow_project_javascript_delta=False,allow_project_typescript_delta=False,allow_typescript_project_source_import_delta=False,allow_multi_static_traits_delta=False,allow_javascript_project_source_import_delta=False,allow_static_trait_defaults_delta=False,allow_generic_static_trait_delta=False,allow_project_cpp_delta=False,allow_project_cpp_trinity_delta=False,allow_generic_receiver_chains_delta=False):
 counts=collections.Counter();rng=random.Random(70181);pins=[digest(x)for x in(exe,dur,ref)];edges=[MIN,MIN+1,-9007199254740993,-64,-3,-2,-1,0,1,2,3,7,63,64,9007199254740993,MAX-1,MAX]+[rng.randint(MIN,MAX)for _ in range(32)];rows=[('first',(x,))for x in edges]+[('second',(x,b))for x,b in itertools.product(edges,(False,True))]+[('positive',(x,))for x in edges]+[('main',())]
 with tempfile.TemporaryDirectory()as td:
  root=Path(td)
  def call(b,*args,reject=False):
   p=subprocess.run([b,'typed',*args],cwd=root,capture_output=True,timeout=60)
   if reject:assert p.returncode!=0 and not p.stdout and p.stderr,(args,p.returncode,p.stdout,p.stderr)
   else:assert p.returncode==0 and not p.stderr,(args,p.returncode,p.stdout,p.stderr)
   return p.stdout
  expected,_=exact_capability_append(call(ref,'capabilities'),None,allow_lexical_blocks_delta=allow_lexical_blocks_delta,allow_project_source_import_delta=not reference_supports_project_source_import,allow_checked_array_get_delta=allow_checked_array_get_delta,allow_kotlin_import_delta=allow_kotlin_import_delta,allow_guarded_dynamic_range_delta=allow_guarded_dynamic_range_delta,allow_csharp_import_delta=allow_csharp_import_delta,allow_local_scalar_loans_delta=allow_local_scalar_loans_delta,allow_swift_import_delta=allow_swift_import_delta,allow_local_shared_reborrows_delta=allow_local_shared_reborrows_delta,allow_zig_import_delta=allow_zig_import_delta,allow_scoped_scalar_loans_delta=allow_scoped_scalar_loans_delta,allow_cpp_import_delta=allow_cpp_import_delta,allow_project_dependency_intent_delta=allow_project_dependency_intent_delta,allow_terminal_branch_loans_delta=allow_terminal_branch_loans_delta,allow_wat_import_delta=allow_wat_import_delta,allow_project_dependency_activation_delta=allow_project_dependency_activation_delta,allow_project_source_import_rust_delta=allow_project_source_import_rust_delta,allow_project_dependency_resolution_delta=allow_project_dependency_resolution_delta,allow_project_source_import_c_delta=allow_project_source_import_c_delta,allow_project_dependency_graph_resolution_delta=allow_project_dependency_graph_resolution_delta,allow_project_python_delta=allow_project_python_delta,allow_project_dependency_graph_lock_delta=allow_project_dependency_graph_lock_delta,allow_project_python_trinity_delta=allow_project_python_trinity_delta,allow_package_metadata_delta=allow_package_metadata_delta,allow_python_project_source_import_delta=allow_python_project_source_import_delta,allow_registry_metadata_delta=allow_registry_metadata_delta,allow_project_javascript_delta=allow_project_javascript_delta,allow_project_typescript_delta=allow_project_typescript_delta,allow_typescript_project_source_import_delta=allow_typescript_project_source_import_delta,allow_multi_static_traits_delta=allow_multi_static_traits_delta,allow_javascript_project_source_import_delta=allow_javascript_project_source_import_delta,allow_static_trait_defaults_delta=allow_static_trait_defaults_delta,allow_generic_static_trait_delta=allow_generic_static_trait_delta,allow_project_cpp_delta=allow_project_cpp_delta,allow_project_cpp_trinity_delta=allow_project_cpp_trinity_delta,allow_generic_receiver_chains_delta=allow_generic_receiver_chains_delta);assert call(exe,'capabilities')==call(dur,'capabilities')==expected
  env=dict(os.environ);env.update(GOTOOLCHAIN='local',GOENV='off',GOFLAGS='',GO111MODULE='on',GOWORK='off',GOPROXY='off',GOSUMDB='off',CGO_ENABLED='0',GOCACHE=str(root/'gocache'),GOPATH=str(root/'gopath'))
  for mut in (False,True):
   src=root/('source'+str(mut));src.mkdir();inputs=dict(SOURCES)
   if mut:inputs['alpha.go']=inputs['alpha.go'].replace('a ^ 3','a | 3')
   for name,text in inputs.items():(src/name).write_text(text)
   mf=src/'go.import';mf.write_bytes(manifest(src));pin=digest(mf);frozen=snap(src);wants=[oracle(n,p,mut)for n,p in rows];changed=sum(oracle(n,p,False)!=w for(n,p),w in zip(rows,wants));assert bool(changed)==mut
   for b in (exe,dur):
    out=root/('output'+str(mut)+b.name);args=['project','import-source',src,'--from','go','--manifest-sha256',pin,'--into',out]
    if reference_supports_project_source_import:
     prior_dir=root/(out.name+'-old');prior_report=call(ref,*args[:-1],prior_dir);assert snap(src)==frozen
    else:call(ref,*args,reject=True);assert not out.exists()and snap(src)==frozen;counts['prior_project_import_refused']+=1
    r=call(b,*args);d=json.loads(r)
    if reference_supports_project_source_import:assert r==prior_report and {f.name:f.read_bytes()for f in out.iterdir()}=={f.name:f.read_bytes()for f in prior_dir.iterdir()};counts['prior_project_source_import_exact']+=1
    assert d['profile']=='genesis-typed-go-project-source-import-v1'and d['project']=='importqa'and d['version']=='0.1.0'and d['source_language']=='go'and d['package']=='durproject'and d['manifest_format']==3 and d['source_manifest_sha256']==pin and d['exact_source_membership']is True and d['source_only']is True and d['locked']is True and d['executed']is False and d['proof']is False
    assert set(f.name for f in out.iterdir())=={'main.dur','alpha.dur','beta.dur','dur.project','dur.lock','project.durir'}
    assert d['dur_manifest_sha256']==digest(out/'dur.project')and d['dur_lock_sha256']==digest(out/'dur.lock')and d['dur_ir_sha256']==digest(out/'project.durir')
    assert (out/'dur.project').read_bytes()==b'DURPROJECT 3\nname importqa\nversion 0.1.0\nprofile typed\nentry main.dur\nmodule alpha.dur\nmodule beta.dur\n'
    expected_rows=[{'source':n,'source_sha256':digest(src/n),'output':n[:-3]+'.dur','output_sha256':digest(out/(n[:-3]+'.dur'))}for n in ('main.go','alpha.go','beta.go')];assert d['source_units']==expected_rows;counts['source_pin_and_mapping_exact']+=3
    assert snap(src)==frozen;before=snap(out);verify=json.loads(call(b,'project','verify',out,'--lock-sha256',d['dur_lock_sha256'],'--budget','65536'));assert verify.get('executed')is False and snap(out)==before;counts['locked_project_verified']+=1
    dup=root/(out.name+'-copy');assert call(b,*args[:-1],dup)==r and {f.name:f.read_bytes()for f in dup.iterdir()}=={f.name:f.read_bytes()for f in out.iterdir()};counts['deterministic_exact']+=1
    call(b,*args,reject=True);assert snap(out)==before and snap(src)==frozen;counts['no_clobber']+=1
    obs=[a.value(a.vm(b,out/'project.durir',a.Case(n,p,w)))for (n,p),w in zip(rows,wants)];assert len(obs)==len(wants)and all(a.same(x,y)for x,y in zip(obs,wants));counts['mutant_vm'if mut else 'original_vm']+=len(obs)
    if mut:counts['expected_changes']+=changed
   if not skip_native:
    # Native original bodies unchanged, except package and main symbol for an offline generated test driver.
    host=root/('native'+str(mut));host.mkdir();(host/'go.mod').write_text('module nativeqa\n\ngo 1.22\n')
    for n,text in inputs.items():(host/n).write_text(text.replace('package durproject','package main',1).replace('func main() int64','func foreignentry() int64',1))
    def atom(v):return str(v).lower()if type(v)is bool else str(v)
    driver='package main\nimport "fmt"\nfunc main(){\n'+''.join('fmt.Println('+('foreignentry'if n=='main'else n)+'('+','.join(map(atom,p))+'))\n'for n,p in rows)+'}\n';(host/'driver.go').write_text(driver);binary=root/('native-bin'+str(mut));r=subprocess.run([go,'build','-buildvcs=false','-mod=readonly','-o',binary,'.'],cwd=host,env=env,capture_output=True,timeout=180);assert r.returncode==0,(r.stdout,r.stderr);actual=subprocess.check_output([binary],cwd=host,timeout=30).decode().splitlines();obs=[v=='true'if v in ('true','false')else int(v)for v in actual];assert len(obs)==len(wants)and all(a.same(x,y)for x,y in zip(obs,wants));counts['mutant_native_original_go'if mut else 'original_native_original_go']+=len(obs)
    if mut:counts['expected_changes']+=changed
  # Adversarial manifest and source test cases. Re-pin malformed source explicitly where appropriate,
  # so hash mismatch alone cannot explain semantic refusal.
  src=root/'adversarial';src.mkdir()
  def reset():
   for f in src.iterdir():
    if f.is_dir()and not f.is_symlink():f.rmdir()
    else:f.unlink()
   for n,text in SOURCES.items():(src/n).write_text(text)
   (src/'go.import').write_bytes(manifest(src))
  reset();mf=src/'go.import';out=root/'refused';base_pin=digest(mf)
  def refuse(label,pin=None,dest=None,source=None):
   args=['project','import-source',source or src,'--from','go','--manifest-sha256',pin or digest(mf),'--into',dest or out];before=snap(root)
   for b in (exe,dur):call(b,*args,reject=True);assert snap(root)==before;counts[label]+=1
  refuse('wrong_manifest_pin_no_write','0'*64);refuse('uppercase_pin_no_write',base_pin.upper());refuse('inside_source_output_no_write',dest=src/'nested')
  out.mkdir();(out/'marker').write_text('retain');refuse('existing_target_no_write');(out/'marker').unlink();out.rmdir()
  (src/'alpha.go').write_text(SOURCES['alpha.go'].replace('a ^ 3','a | 3'));refuse('same_size_old_source_hash_no_write',base_pin);reset()
  for extra in ('go.mod','go.sum','extra.go'):
   (src/extra).write_text('extra');refuse('extra_source_member_no_write');reset()
  (src/'extra').mkdir();refuse('extra_source_directory_no_write');reset()
  (src/'beta.go').unlink();refuse('missing_source_member_no_write');reset()
  backing=root/'backing';backing.write_text(SOURCES['alpha.go']);(src/'alpha.go').unlink();(src/'alpha.go').symlink_to(backing);refuse('symlink_source_no_write');reset()
  manifest_copy=root/'manifestcopy';manifest_copy.write_bytes(mf.read_bytes());mf.unlink();mf.symlink_to(manifest_copy);refuse('symlink_manifest_no_write',base_pin);reset()
  alias=root/'sourcealias';alias.symlink_to(src,target_is_directory=True);refuse('symlink_source_root_no_write',source=alias);alias.unlink()
  for order in (('beta.go','alpha.go'),('alpha.go','alpha.go')):
   mf.write_bytes(manifest(src,order=order));refuse('noncanonical_manifest_no_write');reset()
  mf.write_bytes(manifest(src,pkg='main'));refuse('wrong_package_manifest_no_write');reset()
  for text in ('package durproject\nimport "os"\nfunc first(a int64) int64{return a}\n','package main\nfunc first(a int64) int64{return a}\n','package durproject\nfunc first(a int64) int64{return second(a,true)}\n','package durproject\nfunc first(a int64) int64{return a+1}\n','package durproject\nfunc first(a int64) int64{return a}\nfunc positive(a int64) bool{return true}\n','//go:build windows\n'+SOURCES['alpha.go']):
   (src/'alpha.go').write_text(text);mf.write_bytes(manifest(src));refuse('repinned_unsupported_source_no_write');reset()
  (src/'alpha.go').rename(src/'alpha_windows.go');mf.write_bytes(manifest(src,order=('alpha_windows.go','beta.go')));refuse('platform_suffix_manifest_no_write');reset()
 assert [digest(x)for x in(exe,dur,ref)]==pins
 return dict(candidate_sha256=pins[0],dur_sha256=pins[1],reference_sha256=pins[2],counts=dict(counts),proof=False,unexpected=0)
if __name__=='__main__':
 p=argparse.ArgumentParser()
 for n in ('dur','genesis','reference','go','report'):p.add_argument('--'+n,type=Path,required=True)
 p.add_argument('--skip-native',action='store_true');p.add_argument('--allow-lexical-blocks-delta',action='store_true');p.add_argument('--reference-supports-project-source-import',action='store_true');p.add_argument('--allow-checked-array-get-delta',action='store_true');p.add_argument('--allow-kotlin-import-delta',action='store_true');p.add_argument('--allow-guarded-dynamic-range-delta',action='store_true');p.add_argument('--allow-csharp-import-delta',action='store_true');p.add_argument('--allow-local-scalar-loans-delta',action='store_true');p.add_argument('--allow-swift-import-delta',action='store_true');p.add_argument('--allow-local-shared-reborrows-delta',action='store_true');p.add_argument('--allow-zig-import-delta',action='store_true');p.add_argument('--allow-scoped-scalar-loans-delta',action='store_true');p.add_argument('--allow-cpp-import-delta',action='store_true');p.add_argument('--allow-project-dependency-intent-delta',action='store_true');p.add_argument('--allow-terminal-branch-loans-delta',action='store_true');p.add_argument('--allow-wat-import-delta',action='store_true');p.add_argument('--allow-project-dependency-activation-delta',action='store_true');p.add_argument('--allow-project-source-import-rust-delta',action='store_true');p.add_argument('--allow-project-dependency-resolution-delta',action='store_true');p.add_argument('--allow-project-source-import-c-delta',action='store_true');p.add_argument('--allow-project-dependency-graph-resolution-delta',action='store_true');p.add_argument('--allow-project-python-delta',action='store_true');p.add_argument('--allow-project-dependency-graph-lock-delta',action='store_true');p.add_argument("--allow-project-python-trinity-delta",action="store_true");p.add_argument("--allow-package-metadata-delta",action="store_true");p.add_argument("--allow-python-project-source-import-delta",action="store_true");p.add_argument("--allow-registry-metadata-delta",action="store_true");p.add_argument("--allow-project-javascript-delta",action="store_true");p.add_argument("--allow-project-typescript-delta",action="store_true");p.add_argument("--allow-typescript-project-source-import-delta",action="store_true");p.add_argument("--allow-multi-static-traits-delta",action="store_true");p.add_argument("--allow-javascript-project-source-import-delta",action="store_true");p.add_argument("--allow-static-trait-defaults-delta",action="store_true");p.add_argument("--allow-generic-static-trait-delta",action="store_true");p.add_argument("--allow-project-cpp-delta",action="store_true");p.add_argument("--allow-project-cpp-trinity-delta",action="store_true");p.add_argument("--allow-generic-receiver-chains-delta",action="store_true");u=p.parse_args();u.report.write_text(json.dumps(qualify(u.genesis.resolve(),u.dur.resolve(),u.reference.resolve(),u.go.resolve(),u.skip_native,u.allow_lexical_blocks_delta,u.reference_supports_project_source_import,u.allow_checked_array_get_delta,u.allow_kotlin_import_delta,u.allow_guarded_dynamic_range_delta,u.allow_csharp_import_delta,u.allow_local_scalar_loans_delta,u.allow_swift_import_delta,u.allow_local_shared_reborrows_delta,u.allow_zig_import_delta,u.allow_scoped_scalar_loans_delta,u.allow_cpp_import_delta,u.allow_project_dependency_intent_delta,u.allow_terminal_branch_loans_delta,u.allow_wat_import_delta,u.allow_project_dependency_activation_delta,u.allow_project_source_import_rust_delta,u.allow_project_dependency_resolution_delta,u.allow_project_source_import_c_delta,u.allow_project_dependency_graph_resolution_delta,u.allow_project_python_delta,u.allow_project_dependency_graph_lock_delta,allow_project_python_trinity_delta=u.allow_project_python_trinity_delta,allow_package_metadata_delta=u.allow_package_metadata_delta,allow_python_project_source_import_delta=u.allow_python_project_source_import_delta,allow_registry_metadata_delta=u.allow_registry_metadata_delta,allow_project_javascript_delta=u.allow_project_javascript_delta,allow_project_typescript_delta=u.allow_project_typescript_delta,allow_typescript_project_source_import_delta=u.allow_typescript_project_source_import_delta,allow_multi_static_traits_delta=u.allow_multi_static_traits_delta,allow_javascript_project_source_import_delta=u.allow_javascript_project_source_import_delta,allow_static_trait_defaults_delta=u.allow_static_trait_defaults_delta,allow_generic_static_trait_delta=u.allow_generic_static_trait_delta,allow_project_cpp_delta=u.allow_project_cpp_delta,allow_project_cpp_trinity_delta=u.allow_project_cpp_trinity_delta,allow_generic_receiver_chains_delta=u.allow_generic_receiver_chains_delta),indent=2)+'\n')
