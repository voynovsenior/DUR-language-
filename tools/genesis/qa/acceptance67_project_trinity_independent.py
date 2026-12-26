#!/usr/bin/env python3
"""Independent actual native project Trinity with adversarial input and trusted ELF divergence controls."""
import argparse,collections,hashlib,json,random,tempfile,subprocess,re
from pathlib import Path
from acceptance46_registry import snap
from acceptance53_js_independent import exact_capability_append
MIN=-(1<<63);MAX=(1<<63)-1
OTHER='int sum(int a,int b){return a+b;} int div(int a,int b){return a/b;} int shift(int a,int b){return a<<b;} bool positive(int a){return a>0;} bool pick(bool a,bool b){return a&&b;}\n'
ENTRY='int main(){return sum(20,22);}\n'
def digest(f):return hashlib.sha256(f.read_bytes()).hexdigest()
def val(v):return ['bool',v]if type(v)is bool else ['i64',str(v)]
def oracle(name,args):
 if name=='main':return val(42)
 if name=='positive':return val(args[0]>0)
 if name=='pick':return val(args[0]and args[1])
 a,b=args
 if name=='sum':r=a+b
 elif name=='div':
  if b==0:return ['trap','division_by_zero']
  if a==MIN and b==-1:return ['trap','overflow']
  r=(abs(a)//abs(b))*(1 if (a<0)==(b<0)else -1)
 else:
  if not 0<=b<=63:return ['trap','invalid_shift']
  r=a<<b
 return val(r)if MIN<=r<=MAX else ['trap','overflow']
def qualify(exe,dur,ref,cc,rustc,allow_scalar_match_delta=False,reference_pre_project_verify=False,reference_supports_project_trinity=False,allow_comptime_calls_delta=False,allow_project_go_delta=False,allow_local_standard_sums_delta=False,allow_go_trinity_delta=False,allow_lexical_blocks_delta=False,allow_project_source_import_delta=False,allow_checked_array_get_delta=False,allow_kotlin_import_delta=False,allow_guarded_dynamic_range_delta=False,allow_csharp_import_delta=False,allow_local_scalar_loans_delta=False,allow_swift_import_delta=False,allow_local_shared_reborrows_delta=False,allow_zig_import_delta=False,allow_scoped_scalar_loans_delta=False,allow_cpp_import_delta=False,allow_project_dependency_intent_delta=False,allow_terminal_branch_loans_delta=False,allow_wat_import_delta=False,allow_project_dependency_activation_delta=False,allow_project_source_import_rust_delta=False,allow_project_dependency_resolution_delta=False,go_compiler=None,go_only=False,allow_go_artifact_reproducibility_fix=False,allow_project_source_import_c_delta=False,allow_project_dependency_graph_resolution_delta=False,allow_project_python_delta=False,allow_project_dependency_graph_lock_delta=False,allow_project_python_trinity_delta=False,allow_package_metadata_delta=False,allow_python_project_source_import_delta=False,allow_registry_metadata_delta=False,allow_project_javascript_delta=False,allow_project_typescript_delta=False,allow_typescript_project_source_import_delta=False,allow_multi_static_traits_delta=False,allow_javascript_project_source_import_delta=False,allow_static_trait_defaults_delta=False,allow_generic_static_trait_delta=False,allow_project_cpp_delta=False,allow_project_cpp_trinity_delta=False,allow_generic_receiver_chains_delta=False):
 counts=collections.Counter();compatibility_artifact_hashes=[]
 assert not allow_go_artifact_reproducibility_fix or (reference_supports_project_trinity and go_only),'explicit old-Go-only compatibility mode required'
 pins=[digest(x)for x in(exe,dur,ref)];rng=random.Random(67181)
 with tempfile.TemporaryDirectory()as td:
  root=Path(td)
  def call(b,*args,reject=False):
   p=subprocess.run([b,'typed',*args],cwd=root,capture_output=True,timeout=120)
   if reject:assert p.returncode!=0 and not p.stdout and p.stderr,(args,p.returncode,p.stdout,p.stderr)
   else:assert p.returncode==0 and not p.stderr,(args,p.returncode,p.stdout,p.stderr)
   return p.stdout
  def trinity(b,args,status):
   p=subprocess.run([b,'typed',*args],cwd=root,capture_output=True,timeout=120);assert p.returncode=={'MATCHED_TESTS':0,'FAILED':1,'UNSUPPORTED':2}[status] and not p.stderr,(p.returncode,p.stdout,p.stderr);r=json.loads(p.stdout);assert r['status']==status and r['profile']=='genesis-trinity-native-project-v1' and r['proof']is False and r['compiler_snapshot']is False;return r
  expected,_=exact_capability_append(call(ref,'capabilities'),None,allow_scalar_match_delta=allow_scalar_match_delta,allow_project_morph_verify_delta=reference_pre_project_verify,allow_project_trinity_delta=not reference_supports_project_trinity and not allow_go_trinity_delta,allow_comptime_calls_delta=allow_comptime_calls_delta,allow_project_go_delta=allow_project_go_delta,allow_local_standard_sums_delta=allow_local_standard_sums_delta,allow_go_trinity_delta=allow_go_trinity_delta,allow_lexical_blocks_delta=allow_lexical_blocks_delta,allow_project_source_import_delta=allow_project_source_import_delta,allow_checked_array_get_delta=allow_checked_array_get_delta,allow_kotlin_import_delta=allow_kotlin_import_delta,allow_guarded_dynamic_range_delta=allow_guarded_dynamic_range_delta,allow_csharp_import_delta=allow_csharp_import_delta,allow_local_scalar_loans_delta=allow_local_scalar_loans_delta,allow_swift_import_delta=allow_swift_import_delta,allow_local_shared_reborrows_delta=allow_local_shared_reborrows_delta,allow_zig_import_delta=allow_zig_import_delta,allow_scoped_scalar_loans_delta=allow_scoped_scalar_loans_delta,allow_cpp_import_delta=allow_cpp_import_delta,allow_project_dependency_intent_delta=allow_project_dependency_intent_delta,allow_terminal_branch_loans_delta=allow_terminal_branch_loans_delta,allow_wat_import_delta=allow_wat_import_delta,allow_project_dependency_activation_delta=allow_project_dependency_activation_delta,allow_project_source_import_rust_delta=allow_project_source_import_rust_delta,allow_project_dependency_resolution_delta=allow_project_dependency_resolution_delta,allow_project_source_import_c_delta=allow_project_source_import_c_delta,allow_project_dependency_graph_resolution_delta=allow_project_dependency_graph_resolution_delta,allow_project_python_delta=allow_project_python_delta,allow_project_dependency_graph_lock_delta=allow_project_dependency_graph_lock_delta,allow_project_python_trinity_delta=allow_project_python_trinity_delta,allow_package_metadata_delta=allow_package_metadata_delta,allow_python_project_source_import_delta=allow_python_project_source_import_delta,allow_registry_metadata_delta=allow_registry_metadata_delta,allow_project_javascript_delta=allow_project_javascript_delta,allow_project_typescript_delta=allow_project_typescript_delta,allow_typescript_project_source_import_delta=allow_typescript_project_source_import_delta,allow_multi_static_traits_delta=allow_multi_static_traits_delta,allow_javascript_project_source_import_delta=allow_javascript_project_source_import_delta,allow_static_trait_defaults_delta=allow_static_trait_defaults_delta,allow_generic_static_trait_delta=allow_generic_static_trait_delta,allow_project_cpp_delta=allow_project_cpp_delta,allow_project_cpp_trinity_delta=allow_project_cpp_trinity_delta,allow_generic_receiver_chains_delta=allow_generic_receiver_chains_delta);assert call(exe,'capabilities')==call(dur,'capabilities')==expected
  # Actual ELF fixture emits the wrong scalar; actual ELF compiler shim copies it to the requested private output.
  wrong_src=root/'wrong.c';wrong_src.write_text('#include <stdio.h>\nint main(void){puts("i64 999");return 0;}\n');wrong=root/'wrong';subprocess.run([cc,wrong_src,'-o',wrong],check=True,capture_output=True)
  marker=root/'compiler-marker';shim_src=root/'shim.c';shim=root/'shim';shim_src.write_text('#include <stdio.h>\n#include <sys/stat.h>\nint main(void){FILE*m=fopen('+json.dumps(str(marker))+',"w");if(m){fputs("called",m);fclose(m);}FILE*in=fopen('+json.dumps(str(wrong))+',"rb"),*out=fopen("native-project","wb");if(!in||!out)return 1;char b[4096];size_t n;while((n=fread(b,1,sizeof b,in)))if(fwrite(b,1,n,out)!=n)return 2;fclose(in);if(fclose(out))return 3;return chmod("native-project",0700)!=0;}\n');subprocess.run([cc,shim_src,'-o',shim],check=True,capture_output=True)
  shell=root/'shell';shell.write_text('#!/bin/sh\necho called > '+str(marker)+'\n');shell.chmod(0o700)
  fail_src=root/'fail.c';fail=root/'fail';fail_src.write_text('#include <stdio.h>\nint main(void){fputs("controlled compiler diagnostic\\n",stderr);return 1;}\n');subprocess.run([cc,fail_src,'-o',fail],check=True,capture_output=True)
  rows=[('main',()),('sum',(MAX,1)),('sum',(MIN,-1)),('sum',(20,22)),('div',(9,0)),('div',(MIN,-1)),('div',(-7,3)),('shift',(1,64)),('shift',(MAX,1)),('shift',(-1,63)),('positive',(MIN,)),('positive',(42,)),('pick',(True,False)),('pick',(True,True))]
  for _ in range(25):
   n=rng.choice(('sum','div','shift'));rows.append((n,(rng.choice((MIN,MAX,-3,-1,0,1,7,42)),rng.choice((-1,0,1,2,63,64)))))
  # At least one real returned value, Bool and all three semantic trap categories.
  wants=[oracle(n,a)for n,a in rows];assert {x[1]for x in wants if x[0]=='trap'}=={'overflow','division_by_zero','invalid_shift'}
  vectors=root/'vectors';vectors.write_text('DURVECTORS 1\n'+''.join(n+''.join(' '+str(v).lower()for v in a)+'\n'for n,a in rows));
  targets=(('go',go_compiler),) if go_only else (('c',cc),('rust',rustc));assert not go_only or go_compiler is not None
  for version in (2,3):
   p=root/f'p{version}';p.mkdir();manifest=p/'dur.project';src=p/'main.dur';util=p/'math.dur';manifest.write_text(f'DURPROJECT {version}\nname trinityqa\nversion 0.1.0\nprofile typed\nentry main.dur\n'+('module math.dur\n'if version==3 else ''));src.write_text(ENTRY if version==3 else OTHER+ENTRY)
   if version==3:util.write_text(OTHER)
   for op in ('lock','build'):call(ref,'project',op,p)
   lock=p/'dur.lock';artifact=p/'project.durir';pin=digest(lock)
   for target,compiler in targets:
    out=root/f'out{version}-{target}';old_report=call(ref,'project','convert',p,'--to',target,'--lock-sha256',pin,'--into',out);meta=out/'morph.json';assert meta.read_bytes()==old_report
    args=['project','trinity',p,'--to',target,'--lock-sha256',pin,'--target-dir',out,'--vectors',vectors,'--compiler',compiler,'--compiler-sha256',digest(compiler)];before=snap(root)
    if reference_supports_project_trinity:old_native=trinity(ref,args,'MATCHED_TESTS');assert snap(root)==before
    else:call(ref,*args,reject=True);assert snap(root)==before;counts['prior_trinity_refused']+=1
    for b in (exe,dur):
     r=trinity(b,args,'MATCHED_TESTS')
     if reference_supports_project_trinity:
      if allow_go_artifact_reproducibility_fix:
       assert target=='go' and r.keys()==old_native.keys()
       field='native_artifact_sha256';old_hash=old_native[field];new_hash=r[field]
       assert isinstance(old_hash,str) and isinstance(new_hash,str) and re.fullmatch('[0-9a-f]{64}',old_hash) and re.fullmatch('[0-9a-f]{64}',new_hash)
       assert {k:v for k,v in r.items()if k!=field}=={k:v for k,v in old_native.items()if k!=field}
       repeated=trinity(b,args,'MATCHED_TESTS');assert repeated==r and snap(root)==before,'new Go private builds must reproduce COMPLETE receipt incl artifact hash'
       counts['prior_go_receipt_exact_except_evidenced_artifact_reproducibility']+=1;counts['current_go_full_repeat_exact']+=1
       compatibility_artifact_hashes.append(dict(manifest_format=version,cli=b.name,reference_artifact_sha256=old_hash,current_artifact_sha256=new_hash,repeated_current_artifact_sha256=repeated[field]))
      else:
       assert r==old_native;counts['prior_project_trinity_exact']+=1
       if target=='go':
        repeated=trinity(b,args,'MATCHED_TESTS');assert repeated==r and snap(root)==before,'strict reference and current private builds must reproduce COMPLETE Go receipt'
        counts['current_go_full_repeat_exact']+=1
        compatibility_artifact_hashes.append(dict(manifest_format=version,cli=b.name,reference_artifact_sha256=old_native['native_artifact_sha256'],current_artifact_sha256=r['native_artifact_sha256'],repeated_current_artifact_sha256=repeated['native_artifact_sha256']))
     assert r['compiler_invoked'] and r['compiler_pin_rechecked'] and r['native_executed'] and r['reason']is None and r['matched']==r['vector_count']==len(rows)
     assert r['lock_sha256']==pin and r['ir_sha256']==digest(artifact)and r['morph_manifest_sha256']==digest(meta)and r['vectors_sha256']==digest(vectors)and r['compiler_sha256']==digest(compiler)and re.fullmatch('[0-9a-f]{64}',r['native_artifact_sha256']);assert r['native_trap_contract']=='generic arithmetic trap exit1 stderr; coarse trap-class comparison only'
     for i,(obs,(name,av),want)in enumerate(zip(r['observations'],rows,wants)):
      assert obs==dict(index=i,function=name,args=[val(x)for x in av],vm=want,native=['trap','arithmetic_trap']if want[0]=='trap'else want,matched=True),(obs,want);counts['native_observation_match']+=1
     assert snap(root)==before;counts['actual_pinned_compiler_success']+=1
    def noinvoke(label,argv):
     before=snap(root)
     for b in(exe,dur):
      r=trinity(b,argv,'UNSUPPORTED');assert not r['compiler_invoked'] and not r['native_executed'] and r['matched']==0 and r['observations']==[] and r['reason'];assert snap(root)==before;counts[label]+=1
    fake_args=args[:-3]+[shim,'--compiler-sha256',digest(shim)]
    noinvoke('wrong_compiler_pin_no_invoke',fake_args[:-1]+['0'*64]);assert not marker.exists()
    noinvoke('shell_compiler_refused',args[:-3]+[shell,'--compiler-sha256',digest(shell)]);assert not marker.exists()
    code=next(f for f in out.iterdir()if f.name.startswith('unit_00_'));original=code.read_bytes();code.write_bytes(original+b'\n');noinvoke('edited_target_refused_precompiler',fake_args);code.write_bytes(original)
    extra=out/'build-product';extra.write_text('extra');noinvoke('extra_target_refused_precompiler',fake_args);extra.unlink()
    oldv=vectors.read_bytes();
    for value in (b'DURVECTORS 1\nunknown 1\n',b'DURVECTORS 1\nsum true 2\n',b'DURVECTORS 1\nsum 01 2\n',b'DURVECTORS 1\n'+b'main\n'*65,b'DURVECTORS 1\nmain'):
     vectors.write_bytes(value);noinvoke('malformed_vectors_refused_precompiler',fake_args)
    vectors.write_bytes(oldv);assert not marker.exists()
    # Genuine pinned ELF diversion: wrong observations must be FAILED, not MATCHED or proof.
    project_before=snap(p);target_before=snap(out);r=trinity(exe,fake_args,'FAILED');assert marker.read_text()=='called';marker.unlink();assert r['compiler_invoked']and r['compiler_pin_rechecked']and r['native_executed']and r['matched']==0 and r['vector_count']==len(rows)and r['native_artifact_sha256']==digest(wrong)and all(not x['matched']and x['native']==['i64','999']for x in r['observations']);assert snap(p)==project_before and snap(out)==target_before;counts['intentional_elf_divergence_rows']+=len(rows)
    r=trinity(dur,args[:-3]+[fail,'--compiler-sha256',digest(fail)],'UNSUPPORTED');assert r['compiler_invoked']and r['compiler_pin_rechecked']and not r['native_executed']and r['reason'];assert snap(p)==project_before and snap(out)==target_before;counts['actual_build_failure_not_proof']+=1
 assert [digest(x)for x in(exe,dur,ref)]==pins
 return dict(candidate_sha256=pins[0],dur_sha256=pins[1],reference_sha256=pins[2],counts=dict(counts),go_artifact_compatibility_mode='old random private-build artifact digest only; all other fields exact; current private builds reproducible' if allow_go_artifact_reproducibility_fix else 'strict-complete-receipt',compatibility_artifact_hashes=compatibility_artifact_hashes,proof=False,unexpected=0)
if __name__=='__main__':
 p=argparse.ArgumentParser()
 for n in ('dur','genesis','reference','cc','rustc','report'):p.add_argument('--'+n,type=Path,required=True)
 p.add_argument('--allow-scalar-match-delta',action='store_true');p.add_argument('--reference-pre-project-verify',action='store_true');p.add_argument('--reference-supports-project-trinity',action='store_true');p.add_argument('--allow-comptime-calls-delta',action='store_true');p.add_argument('--allow-project-go-delta',action='store_true');p.add_argument('--allow-local-standard-sums-delta',action='store_true');p.add_argument('--allow-go-trinity-delta',action='store_true');p.add_argument('--go-compiler',type=Path);p.add_argument('--go-only',action='store_true');p.add_argument('--allow-lexical-blocks-delta',action='store_true');p.add_argument('--allow-project-source-import-delta',action='store_true');p.add_argument('--allow-checked-array-get-delta',action='store_true');p.add_argument('--allow-kotlin-import-delta',action='store_true');p.add_argument('--allow-guarded-dynamic-range-delta',action='store_true');p.add_argument('--allow-csharp-import-delta',action='store_true');p.add_argument('--allow-local-scalar-loans-delta',action='store_true');p.add_argument('--allow-swift-import-delta',action='store_true');p.add_argument('--allow-local-shared-reborrows-delta',action='store_true');p.add_argument('--allow-zig-import-delta',action='store_true');p.add_argument('--allow-scoped-scalar-loans-delta',action='store_true');p.add_argument('--allow-cpp-import-delta',action='store_true');p.add_argument('--allow-project-dependency-intent-delta',action='store_true');p.add_argument('--allow-terminal-branch-loans-delta',action='store_true');p.add_argument('--allow-wat-import-delta',action='store_true');p.add_argument('--allow-project-dependency-activation-delta',action='store_true');p.add_argument('--allow-project-source-import-rust-delta',action='store_true');p.add_argument('--allow-project-dependency-resolution-delta',action='store_true');p.add_argument('--allow-go-artifact-reproducibility-fix',action='store_true');p.add_argument('--allow-project-source-import-c-delta',action='store_true');p.add_argument('--allow-project-dependency-graph-resolution-delta',action='store_true');p.add_argument('--allow-project-python-delta',action='store_true');p.add_argument('--allow-project-dependency-graph-lock-delta',action='store_true');p.add_argument("--allow-project-python-trinity-delta",action="store_true");p.add_argument("--allow-package-metadata-delta",action="store_true");p.add_argument("--allow-python-project-source-import-delta",action="store_true");p.add_argument("--allow-registry-metadata-delta",action="store_true");p.add_argument("--allow-project-javascript-delta",action="store_true");p.add_argument("--allow-project-typescript-delta",action="store_true");p.add_argument("--allow-typescript-project-source-import-delta",action="store_true");p.add_argument("--allow-multi-static-traits-delta",action="store_true");p.add_argument("--allow-javascript-project-source-import-delta",action="store_true");p.add_argument("--allow-static-trait-defaults-delta",action="store_true");p.add_argument("--allow-generic-static-trait-delta",action="store_true");p.add_argument("--allow-project-cpp-delta",action="store_true");p.add_argument("--allow-project-cpp-trinity-delta",action="store_true");p.add_argument("--allow-generic-receiver-chains-delta",action="store_true");u=p.parse_args();u.report.write_text(json.dumps(qualify(*[getattr(u,n).resolve()for n in ('genesis','dur','reference','cc','rustc')],u.allow_scalar_match_delta,u.reference_pre_project_verify,u.reference_supports_project_trinity,u.allow_comptime_calls_delta,u.allow_project_go_delta,u.allow_local_standard_sums_delta,u.allow_go_trinity_delta,u.allow_lexical_blocks_delta,u.allow_project_source_import_delta,u.allow_checked_array_get_delta,u.allow_kotlin_import_delta,u.allow_guarded_dynamic_range_delta,u.allow_csharp_import_delta,u.allow_local_scalar_loans_delta,u.allow_swift_import_delta,u.allow_local_shared_reborrows_delta,u.allow_zig_import_delta,u.allow_scoped_scalar_loans_delta,u.allow_cpp_import_delta,u.allow_project_dependency_intent_delta,u.allow_terminal_branch_loans_delta,u.allow_wat_import_delta,u.allow_project_dependency_activation_delta,u.allow_project_source_import_rust_delta,u.allow_project_dependency_resolution_delta,u.go_compiler.resolve() if u.go_compiler else None,u.go_only,u.allow_go_artifact_reproducibility_fix,u.allow_project_source_import_c_delta,u.allow_project_dependency_graph_resolution_delta,u.allow_project_python_delta,u.allow_project_dependency_graph_lock_delta,allow_project_python_trinity_delta=u.allow_project_python_trinity_delta,allow_package_metadata_delta=u.allow_package_metadata_delta,allow_python_project_source_import_delta=u.allow_python_project_source_import_delta,allow_registry_metadata_delta=u.allow_registry_metadata_delta,allow_project_javascript_delta=u.allow_project_javascript_delta,allow_project_typescript_delta=u.allow_project_typescript_delta,allow_typescript_project_source_import_delta=u.allow_typescript_project_source_import_delta,allow_multi_static_traits_delta=u.allow_multi_static_traits_delta,allow_javascript_project_source_import_delta=u.allow_javascript_project_source_import_delta,allow_static_trait_defaults_delta=u.allow_static_trait_defaults_delta,allow_generic_static_trait_delta=u.allow_generic_static_trait_delta,allow_project_cpp_delta=u.allow_project_cpp_delta,allow_project_cpp_trinity_delta=u.allow_project_cpp_trinity_delta,allow_generic_receiver_chains_delta=u.allow_generic_receiver_chains_delta),indent=2)+'\n')
