#!/usr/bin/env python3
"""Independent Go project export/exact regeneration and native offline build qualification."""
import argparse,collections,hashlib,json,os,tempfile,subprocess
from pathlib import Path
from acceptance46_registry import snap
from acceptance53_js_independent import exact_capability_append

def digest(f):return hashlib.sha256(f.read_bytes()).hexdigest()
def qualify(exe,dur,ref,go,allow_comptime_calls_delta=False,reference_supports_project_go=False,allow_local_standard_sums_delta=False,allow_go_trinity_delta=False,allow_lexical_blocks_delta=False,allow_project_source_import_delta=False,allow_checked_array_get_delta=False,allow_kotlin_import_delta=False,allow_guarded_dynamic_range_delta=False,allow_csharp_import_delta=False,allow_local_scalar_loans_delta=False,allow_swift_import_delta=False,allow_local_shared_reborrows_delta=False,allow_zig_import_delta=False,allow_scoped_scalar_loans_delta=False,allow_cpp_import_delta=False,allow_project_dependency_intent_delta=False,allow_terminal_branch_loans_delta=False,allow_wat_import_delta=False,allow_project_dependency_activation_delta=False,allow_project_source_import_rust_delta=False,allow_project_dependency_resolution_delta=False,reference_supports_go_trinity=False,allow_project_source_import_c_delta=False,allow_project_dependency_graph_resolution_delta=False,allow_project_python_delta=False,allow_project_dependency_graph_lock_delta=False):
 assert not(reference_supports_go_trinity and allow_go_trinity_delta),'reference already supports Go Trinity, no introduction delta'
 counts=collections.Counter();pins=[digest(x)for x in(exe,dur,ref)];assert subprocess.check_output([go,'version']).startswith(b'go version go1.27.5 ')
 with tempfile.TemporaryDirectory()as td:
  root=Path(td)
  def call(b,*args,reject=False):
   p=subprocess.run([b,'typed',*args],cwd=root,capture_output=True,timeout=60)
   if reject:assert p.returncode!=0 and not p.stdout and p.stderr,(args,p.returncode,p.stdout,p.stderr)
   else:assert p.returncode==0 and not p.stderr,(args,p.returncode,p.stdout,p.stderr)
   return p.stdout
  expected,_=exact_capability_append(call(ref,'capabilities'),None,allow_comptime_calls_delta=allow_comptime_calls_delta,allow_project_go_delta=not reference_supports_project_go,allow_local_standard_sums_delta=allow_local_standard_sums_delta,allow_go_trinity_delta=allow_go_trinity_delta,allow_lexical_blocks_delta=allow_lexical_blocks_delta,allow_project_source_import_delta=allow_project_source_import_delta,allow_checked_array_get_delta=allow_checked_array_get_delta,allow_kotlin_import_delta=allow_kotlin_import_delta,allow_guarded_dynamic_range_delta=allow_guarded_dynamic_range_delta,allow_csharp_import_delta=allow_csharp_import_delta,allow_local_scalar_loans_delta=allow_local_scalar_loans_delta,allow_swift_import_delta=allow_swift_import_delta,allow_local_shared_reborrows_delta=allow_local_shared_reborrows_delta,allow_zig_import_delta=allow_zig_import_delta,allow_scoped_scalar_loans_delta=allow_scoped_scalar_loans_delta,allow_cpp_import_delta=allow_cpp_import_delta,allow_project_dependency_intent_delta=allow_project_dependency_intent_delta,allow_terminal_branch_loans_delta=allow_terminal_branch_loans_delta,allow_wat_import_delta=allow_wat_import_delta,allow_project_dependency_activation_delta=allow_project_dependency_activation_delta,allow_project_source_import_rust_delta=allow_project_source_import_rust_delta,allow_project_dependency_resolution_delta=allow_project_dependency_resolution_delta,allow_project_source_import_c_delta=allow_project_source_import_c_delta,allow_project_dependency_graph_resolution_delta=allow_project_dependency_graph_resolution_delta,allow_project_python_delta=allow_project_python_delta,allow_project_dependency_graph_lock_delta=allow_project_dependency_graph_lock_delta);assert call(exe,'capabilities')==call(dur,'capabilities')==expected
  env=dict(os.environ);env.update(GOTOOLCHAIN='local',GOENV='off',GOFLAGS='',GO111MODULE='on',GOWORK='off',GOPROXY='off',GOSUMDB='off',CGO_ENABLED='0',GOCACHE=str(root/'gocache'),GOPATH=str(root/'gopath'))
  modules={'windows.dur':'int win(int a){return a^3;}\n','arm64.dur':'int arm(int a){return a+4;}\n','test.dur':'int testfn(int a){return a-4;}\n','linux.dur':'int lin(int a){mut int x=a;if(a>0){x+=1;}else{x-=1;}return x;}\n'}
  for version in (2,3):
   p=root/f'p{version}';p.mkdir();manifest=p/'dur.project';src=p/'main.dur';entry='int main(){return testfn(arm(lin(win(40))));}\n';manifest.write_text(f'DURPROJECT {version}\nname morphqa\nversion 0.1.0\nprofile typed\nentry main.dur\n'+(''.join('module '+n+'\n'for n in sorted(modules))if version==3 else ''));src.write_text(entry if version==3 else ''.join(modules.values())+entry)
   if version==3:
    for n,v in modules.items():(p/n).write_text(v)
   for op in ('lock','build'):call(ref,'project',op,p)
   lock=p/'dur.lock';artifact=p/'project.durir';pin=digest(lock);frozen=snap(p);want=44;assert json.loads(call(exe,'run',artifact))['value']=={'int':str(want)}
   for target in ('c','rust'):
    old=root/f'old{version}-{target}';new=root/f'new{version}-{target}';args=['project','convert',p,'--to',target,'--lock-sha256',pin,'--into'];assert call(ref,*args,old)==call(exe,*args,new) and {f.name:f.read_bytes()for f in old.iterdir()}=={f.name:f.read_bytes()for f in new.iterdir()};counts['prior_project_export_exact']+=1
    assert call(ref,'project','verify-morph',p,'--to',target,'--lock-sha256',pin,'--target-dir',old)==call(exe,'project','verify-morph',p,'--to',target,'--lock-sha256',pin,'--target-dir',new);counts['prior_project_verify_exact']+=1
   for b in (exe,dur):
    out=root/f'out{version}-{b.name}';dest=root/(out.name+'-copy');convert=['project','convert',p,'--to','go','--lock-sha256',pin,'--into',out];verify=['project','verify-morph',p,'--to','go','--lock-sha256',pin,'--target-dir',out];
    if reference_supports_project_go:
     old_dest=root/(out.name+'-old');old_go=call(ref,*convert[:-1],old_dest);old_verify=call(ref,*verify[:-1],old_dest)
    else:call(ref,*convert,reject=True);assert not out.exists();counts['prior_go_project_refused']+=1
    r=call(b,*convert);report=json.loads(r)
    if reference_supports_project_go:assert r==old_go and {f.name:f.read_bytes()for f in out.iterdir()}=={f.name:f.read_bytes()for f in old_dest.iterdir()};counts['prior_go_project_exact']+=1
    assert report['target']=='go'and report['proof']is False and report['executed']is False and (out/'morph.json').read_bytes()==r and snap(p)==frozen
    assert b'go build -buildvcs=false -mod=readonly' in (out/'README.md').read_bytes() or b'go build -mod=readonly -buildvcs=false' in (out/'README.md').read_bytes();assert (out/'go.mod').read_text()=='module dur-morph.local/morphqa\n\ngo 1.22\n'and not(out/'go.sum').exists();assert (out/'source.durir').read_bytes()==artifact.read_bytes()and(out/'source.dur.lock').read_bytes()==lock.read_bytes()and(out/'source.dur.project').read_bytes()==manifest.read_bytes();counts['provenance_exact']+=1
    mapping={u['source']:u for u in report['units']};assert mapping['main.dur']['output'].endswith('_durunit.go') and None in mapping
    if version==3:
     for name in modules:assert mapping[name]['output'].endswith('_durunit.go') and (out/mapping[name]['output']).is_file();counts['platform_neutral_module']+=1
    for row in report['outputs']:f=out/row['file'];assert digest(f)==row['sha256']and f.stat().st_size==row['bytes'];counts['member_hash']+=1
    before=snap(out);verified_raw=call(b,*verify);verified=json.loads(verified_raw)
    if reference_supports_project_go:assert verified_raw==old_verify;counts['prior_go_verify_exact']+=1
    assert snap(out)==before and verified['verified']is True and verified['proof']is False and verified['executed']is False and verified['wrote_files']is False and verified['export']==report;counts['go_verify_read_only']+=1
    assert call(b,*convert[:-1],dest)==r and {f.name:f.read_bytes()for f in dest.iterdir()}=={f.name:f.read_bytes()for f in out.iterdir()};counts['deterministic_bytes']+=1
    call(b,*convert,reject=True);assert snap(out)==before;counts['no_clobber']+=1
    # Build outside exported directory, verify directory stays pristine before and after build.
    binary=root/(out.name+'-native');v=subprocess.run([go,'build','-buildvcs=false','-mod=readonly','-o',binary,'.'],cwd=out,env=env,capture_output=True,timeout=180);assert v.returncode==0,(v.stdout,v.stderr);assert subprocess.check_output([binary],cwd=out,timeout=30)==b'44\n'and snap(out)==before;counts['actual_native_go']+=1
    # Edit actual generated entry source, verify refuses then, native output changes.
    unit=out/mapping['main.dur']['output'];original=unit.read_text();assert original.count('int64(40)')==1;unit.write_text(original.replace('int64(40)','int64(41)',1));changed=snap(out);call(b,*verify,reject=True);assert snap(out)==changed;counts['edited_verify_no_write']+=1
    binary2=root/(out.name+'-edit');v=subprocess.run([go,'build','-buildvcs=false','-mod=readonly','-o',binary2,'.'],cwd=out,env=env,capture_output=True,timeout=180);assert v.returncode==0,(v.stdout,v.stderr);assert subprocess.check_output([binary2],cwd=out,timeout=30)==b'43\n';counts['editable_native_control']+=1
    unit.write_text(original);assert json.loads(call(b,*verify))['verified']is True;extra=out/'dur-program';extra.write_text('build product');bad=snap(out);call(b,*verify,reject=True);assert snap(out)==bad;extra.unlink();counts['extra_member_no_write']+=1
    wrong=root/(out.name+'-wrong');call(b,*convert[:-4],'--lock-sha256','0'*64,'--into',wrong,reject=True);assert not wrong.exists()and snap(p)==frozen;counts['bad_source_pin_no_write']+=1
    # New reference/candidate may both support Go Trinity: reject a dirty target before compiler launch.
    vectors=root/'vectors';vectors.write_text('DURVECTORS 1\nmain\n')
    if reference_supports_go_trinity:
     extra=out/'unexpected-build-product';extra.write_text('dirty');bad=snap(root)
     for runner in (b,ref):
      r=subprocess.run([runner,'typed','project','trinity',p,'--to','go','--lock-sha256',pin,'--target-dir',out,'--vectors',vectors,'--compiler',go,'--compiler-sha256',digest(go)],capture_output=True,timeout=30)
      assert r.returncode==2 and not r.stderr and snap(root)==bad;receipt=json.loads(r.stdout);assert receipt['status']=='UNSUPPORTED' and receipt['proof']is False and receipt['compiler_invoked']is False and receipt['native_executed']is False and receipt['reason'];counts['dirty_go_trinity_refused_before_compiler_no_write']+=1
     extra.unlink()
    else:
     bad=snap(out);r=subprocess.run([ref if allow_go_trinity_delta else b,'typed','project','trinity',p,'--to','go','--lock-sha256',pin,'--target-dir',out,'--vectors',vectors,'--compiler',go,'--compiler-sha256',digest(go)],capture_output=True,timeout=30);assert r.returncode!=0 and snap(out)==bad
     if r.stdout:
      receipt=json.loads(r.stdout);assert receipt['status']=='UNSUPPORTED' and receipt['proof']is False and receipt['compiler_invoked']is False
     counts['prior_go_trinity_not_supported'if allow_go_trinity_delta else 'go_trinity_not_supported']+=1
 assert [digest(x)for x in(exe,dur,ref)]==pins
 return dict(candidate_sha256=pins[0],dur_sha256=pins[1],reference_sha256=pins[2],go_sha256=digest(go),counts=dict(counts),proof=False,unexpected=0)
if __name__=='__main__':
 p=argparse.ArgumentParser()
 for n in ('dur','genesis','reference','go','report'):p.add_argument('--'+n,type=Path,required=True)
 p.add_argument('--allow-comptime-calls-delta',action='store_true');p.add_argument('--reference-supports-project-go',action='store_true');p.add_argument('--allow-local-standard-sums-delta',action='store_true');p.add_argument('--allow-go-trinity-delta',action='store_true');p.add_argument('--allow-lexical-blocks-delta',action='store_true');p.add_argument('--allow-project-source-import-delta',action='store_true');p.add_argument('--allow-checked-array-get-delta',action='store_true');p.add_argument('--allow-kotlin-import-delta',action='store_true');p.add_argument('--allow-guarded-dynamic-range-delta',action='store_true');p.add_argument('--allow-csharp-import-delta',action='store_true');p.add_argument('--allow-local-scalar-loans-delta',action='store_true');p.add_argument('--allow-swift-import-delta',action='store_true');p.add_argument('--allow-local-shared-reborrows-delta',action='store_true');p.add_argument('--allow-zig-import-delta',action='store_true');p.add_argument('--allow-scoped-scalar-loans-delta',action='store_true');p.add_argument('--allow-cpp-import-delta',action='store_true');p.add_argument('--allow-project-dependency-intent-delta',action='store_true');p.add_argument('--allow-terminal-branch-loans-delta',action='store_true');p.add_argument('--allow-wat-import-delta',action='store_true');p.add_argument('--allow-project-dependency-activation-delta',action='store_true');p.add_argument('--allow-project-source-import-rust-delta',action='store_true');p.add_argument('--allow-project-dependency-resolution-delta',action='store_true');p.add_argument('--reference-supports-go-trinity',action='store_true');p.add_argument('--allow-project-source-import-c-delta',action='store_true');p.add_argument('--allow-project-dependency-graph-resolution-delta',action='store_true');p.add_argument('--allow-project-python-delta',action='store_true');p.add_argument('--allow-project-dependency-graph-lock-delta',action='store_true');u=p.parse_args();u.report.write_text(json.dumps(qualify(u.genesis.resolve(),u.dur.resolve(),u.reference.resolve(),u.go.resolve(),u.allow_comptime_calls_delta,u.reference_supports_project_go,u.allow_local_standard_sums_delta,u.allow_go_trinity_delta,u.allow_lexical_blocks_delta,u.allow_project_source_import_delta,u.allow_checked_array_get_delta,u.allow_kotlin_import_delta,u.allow_guarded_dynamic_range_delta,u.allow_csharp_import_delta,u.allow_local_scalar_loans_delta,u.allow_swift_import_delta,u.allow_local_shared_reborrows_delta,u.allow_zig_import_delta,u.allow_scoped_scalar_loans_delta,u.allow_cpp_import_delta,u.allow_project_dependency_intent_delta,u.allow_terminal_branch_loans_delta,u.allow_wat_import_delta,u.allow_project_dependency_activation_delta,u.allow_project_source_import_rust_delta,u.allow_project_dependency_resolution_delta,u.reference_supports_go_trinity,u.allow_project_source_import_c_delta,u.allow_project_dependency_graph_resolution_delta,u.allow_project_python_delta,u.allow_project_dependency_graph_lock_delta),indent=2)+'\n')
