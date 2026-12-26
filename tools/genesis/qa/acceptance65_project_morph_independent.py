#!/usr/bin/env python3
"""Independent actual multi-unit editable C/Rust target project and immutable provenance checks."""
import argparse,collections,hashlib,json,subprocess,tempfile
from pathlib import Path
import acceptance32 as a
from acceptance46_registry import snap
from acceptance53_js_independent import exact_capability_append

def digest(f):return hashlib.sha256(f.read_bytes()).hexdigest()
def qualify(exe,dur,ref,cc,rustc,allow_task_flow_delta=False,reference_supports_project_morph=False,allow_async_source_delta=False,allow_project_morph_verify_delta=False,allow_scalar_match_delta=False,allow_project_trinity_delta=False,allow_comptime_calls_delta=False,allow_project_go_delta=False,allow_local_standard_sums_delta=False,allow_go_trinity_delta=False,allow_lexical_blocks_delta=False,allow_project_source_import_delta=False,allow_checked_array_get_delta=False,allow_kotlin_import_delta=False,allow_guarded_dynamic_range_delta=False,allow_csharp_import_delta=False,allow_local_scalar_loans_delta=False,allow_swift_import_delta=False,allow_local_shared_reborrows_delta=False,allow_zig_import_delta=False,allow_scoped_scalar_loans_delta=False,allow_cpp_import_delta=False,allow_project_dependency_intent_delta=False,allow_terminal_branch_loans_delta=False,allow_wat_import_delta=False,allow_project_dependency_activation_delta=False,allow_project_source_import_rust_delta=False,allow_project_dependency_resolution_delta=False,allow_project_source_import_c_delta=False,allow_project_dependency_graph_resolution_delta=False,allow_project_python_delta=False,allow_project_dependency_graph_lock_delta=False,allow_project_python_trinity_delta=False,allow_package_metadata_delta=False):
 counts=collections.Counter();pins=[digest(x)for x in (exe,dur,ref)]
 with tempfile.TemporaryDirectory() as td:
  root=Path(td)
  def call(b,*args,reject=False):
   p=subprocess.run([b,'typed',*args],cwd=root,capture_output=True,timeout=60)
   if reject:assert p.returncode!=0 and not p.stdout and p.stderr,(args,p.returncode,p.stdout,p.stderr)
   else:assert p.returncode==0 and not p.stderr,(args,p.returncode,p.stdout,p.stderr)
   return p.stdout
  expected,_=exact_capability_append(call(ref,'capabilities'),None,allow_task_flow_delta=allow_task_flow_delta,allow_project_morph_delta=not reference_supports_project_morph,allow_async_source_delta=allow_async_source_delta,allow_project_morph_verify_delta=allow_project_morph_verify_delta,allow_scalar_match_delta=allow_scalar_match_delta,allow_project_trinity_delta=allow_project_trinity_delta,allow_comptime_calls_delta=allow_comptime_calls_delta,allow_project_go_delta=allow_project_go_delta,allow_local_standard_sums_delta=allow_local_standard_sums_delta,allow_go_trinity_delta=allow_go_trinity_delta,allow_lexical_blocks_delta=allow_lexical_blocks_delta,allow_project_source_import_delta=allow_project_source_import_delta,allow_checked_array_get_delta=allow_checked_array_get_delta,allow_kotlin_import_delta=allow_kotlin_import_delta,allow_guarded_dynamic_range_delta=allow_guarded_dynamic_range_delta,allow_csharp_import_delta=allow_csharp_import_delta,allow_local_scalar_loans_delta=allow_local_scalar_loans_delta,allow_swift_import_delta=allow_swift_import_delta,allow_local_shared_reborrows_delta=allow_local_shared_reborrows_delta,allow_zig_import_delta=allow_zig_import_delta,allow_scoped_scalar_loans_delta=allow_scoped_scalar_loans_delta,allow_cpp_import_delta=allow_cpp_import_delta,allow_project_dependency_intent_delta=allow_project_dependency_intent_delta,allow_terminal_branch_loans_delta=allow_terminal_branch_loans_delta,allow_wat_import_delta=allow_wat_import_delta,allow_project_dependency_activation_delta=allow_project_dependency_activation_delta,allow_project_source_import_rust_delta=allow_project_source_import_rust_delta,allow_project_dependency_resolution_delta=allow_project_dependency_resolution_delta,allow_project_source_import_c_delta=allow_project_source_import_c_delta,allow_project_dependency_graph_resolution_delta=allow_project_dependency_graph_resolution_delta,allow_project_python_delta=allow_project_python_delta,allow_project_dependency_graph_lock_delta=allow_project_dependency_graph_lock_delta,allow_project_python_trinity_delta=allow_project_python_trinity_delta,allow_package_metadata_delta=allow_package_metadata_delta);assert call(exe,'capabilities')==call(dur,'capabilities')==expected
  for version in (2,3):
   for variant in (0,1):
    p=root/f'p{version}-{variant}';p.mkdir();manifest=p/'dur.project';src=p/'main.dur';util=p/'math-util.dur';x=40 if variant==0 else 41;want=x^3
    module='int transform(int x){mut int y=x;if(x>0){y^=3;}else{y^=1;}return y;}\n';entry=f'int main(){{return transform({x});}}\n'
    manifest.write_text(f'DURPROJECT {version}\nname morphqa\nversion 0.1.0\nprofile typed\nentry main.dur\n'+('module math-util.dur\n'if version==3 else ''))
    src.write_text(entry if version==3 else module+entry)
    if version==3:util.write_text(module)
    for op in ('lock','build'):call(ref,'project',op,p)
    lock=p/'dur.lock';artifact=p/'project.durir';pin=digest(lock);frozen=snap(p)
    assert json.loads(call(exe,'run',artifact))['value']=={'int':str(want)}
    for b in (exe,dur):
     for target in ('c','rust'):
      dest=root/f'out{version}-{variant}-{b.name}-{target}'
      args=['project','convert',p,'--to',target,'--lock-sha256',pin,'--into',dest]
      if reference_supports_project_morph:
       old_dest=root/(dest.name+'-old');old_code=call(ref,*args[:-1],old_dest);assert snap(p)==frozen
      else:call(ref,*args,reject=True);assert not dest.exists();counts['prior_project_export_refused']+=1
      call(b,*args[:-4], '--lock-sha256','0'*64,'--into',dest,reject=True);assert not dest.exists() and snap(p)==frozen;counts['wrong_pin_no_write']+=1
      code=call(b,*args);assert (dest/'morph.json').read_bytes()==code and snap(p)==frozen
      if reference_supports_project_morph:assert code==old_code and {f.name:f.read_bytes()for f in dest.iterdir()}=={f.name:f.read_bytes()for f in old_dest.iterdir()};counts['prior_project_morph_exact']+=1
      report=json.loads(code);assert report['target']==target and report['manifest_format']==version and report['locked'] is True and report['built_ir_verified'] is True and report['executed'] is False and report['proof'] is False and report['original_source_included'] is False
      assert report['manifest_sha256']==digest(manifest) and report['lock_sha256']==pin and report['ir_sha256']==digest(artifact)
      assert (dest/'source.dur.project').read_bytes()==manifest.read_bytes() and (dest/'source.dur.lock').read_bytes()==lock.read_bytes() and (dest/'source.durir').read_bytes()==artifact.read_bytes();counts['provenance_exact']+=1
      assert {f['file'] for f in report['sources']}==({'main.dur','math-util.dur'}if version==3 else {'main.dur'})
      assert all(digest(p/f['file'])==f['sha256']for f in report['sources'])
      assert {f['file']for f in report['outputs']}=={f.name for f in dest.iterdir()}-{'morph.json'}
      for f in report['outputs']:assert f['sha256']==digest(dest/f['file']) and f['bytes']==(dest/f['file']).stat().st_size;counts['output_hash_rows']+=1
      mapping={u['source']:set(u['functions'])for u in report['units']};assert 'main' in mapping['main.dur'] and 'transform' in mapping['math-util.dur' if version==3 else 'main.dur'];assert None in mapping and mapping[None];counts['declaration_unit_mapping']+=1
      prior=snap(dest);call(b,*args,reject=True);assert snap(dest)==prior and snap(p)==frozen;counts['no_clobber']+=1
      duplicate=root/(dest.name+'-copy');code2=call(b,*args[:-1],duplicate);assert code2==code and {f.name:f.read_bytes()for f in duplicate.iterdir()}=={f.name:f.read_bytes()for f in dest.iterdir()};counts['deterministic_bytes']+=1
      if target=='c':
       files=sorted(f.name for f in dest.glob('*.c'));assert len(files)>=3
       for opt in ('-O0','-O2'):
        native=dest/('native'+opt);r=subprocess.run([cc,'-std=c11',opt,'-Wall','-Wextra','-fsanitize=undefined','-fno-sanitize-recover=all',*files,'-o',native],cwd=dest,capture_output=True,timeout=60);assert r.returncode==0,(r.stdout,r.stderr);actual=subprocess.check_output([native],cwd=dest,timeout=30);assert actual==str(want).encode()+b'\n';counts['native_c']+=1
      else:
       assert len(list(dest.glob('*.rs')))>=3
       for opt in ('0','3'):
        native=dest/('native'+opt);r=subprocess.run([rustc,'--edition=2021','-C','opt-level='+opt,'main.rs','-o',native],cwd=dest,capture_output=True,timeout=120);assert r.returncode==0,(r.stdout,r.stderr);actual=subprocess.check_output([native],cwd=dest,timeout=30);assert actual==str(want).encode()+b'\n';counts['native_rust']+=1
      # A user-editable module really changes native behavior; original metadata must then expose the changed hash.
      main_unit=next(u['output']for u in report['units']if u['source']=='main.dur');edited=duplicate/main_unit
      old_token=f'INT64_C({x})'if target=='c'else f'{x}i64';new_token=f'INT64_C({x+1})'if target=='c'else f'{x+1}i64'
      original=edited.read_text();assert original.count(old_token)==1;edited.write_text(original.replace(old_token,new_token,1));record=next(f for f in report['outputs']if f['file']==main_unit);assert digest(edited)!=record['sha256'];counts['editable_hash_invalidated']+=1
      native=duplicate/'edited-native';cmd=([cc,'-std=c11','-O2','-fsanitize=undefined','-fno-sanitize-recover=all',*[f.name for f in sorted(duplicate.glob('*.c'))],'-o',native]if target=='c'else[rustc,'--edition=2021','-C','opt-level=3','main.rs','-o',native]);r=subprocess.run(cmd,cwd=duplicate,capture_output=True,timeout=120);assert r.returncode==0,(r.stdout,r.stderr);actual=subprocess.check_output([native],cwd=duplicate,timeout=30);assert actual==str((x+1)^3).encode()+b'\n' and actual!=str(want).encode()+b'\n';counts['editable_native_control']+=1
      assert snap(p)==frozen
    # Stale original source and tampered built wire must be rejected independently, without output or repair.
    src_bytes=src.read_bytes();src.write_bytes(src_bytes+b'\n');tampered=snap(p);dest=root/f'stale{version}-{variant}'
    for b in (exe,dur):call(b,'project','convert',p,'--to','c','--lock-sha256',pin,'--into',dest,reject=True);assert snap(p)==tampered and not dest.exists();counts['stale_source_no_write']+=1
    src.write_bytes(src_bytes);artifact.write_bytes(artifact.read_bytes()+b'\n');tampered=snap(p)
    for b in (exe,dur):call(b,'project','convert',p,'--to','rust','--lock-sha256',pin,'--into',dest,reject=True);assert snap(p)==tampered and not dest.exists();counts['tampered_ir_no_write']+=1
 assert [digest(x)for x in(exe,dur,ref)]==pins
 return dict(candidate_sha256=pins[0],dur_sha256=pins[1],reference_sha256=pins[2],counts=dict(counts),proof=False,unexpected=0)
if __name__=='__main__':
 p=argparse.ArgumentParser()
 for n in ('dur','genesis','reference','rustc','report'):p.add_argument('--'+n,type=Path,required=True)
 p.add_argument('--cc',default='cc');p.add_argument('--allow-task-flow-delta',action='store_true');p.add_argument('--reference-supports-project-morph',action='store_true');p.add_argument('--allow-async-source-delta',action='store_true');p.add_argument('--allow-project-morph-verify-delta',action='store_true');p.add_argument('--allow-scalar-match-delta',action='store_true');p.add_argument('--allow-project-trinity-delta',action='store_true');p.add_argument('--allow-comptime-calls-delta',action='store_true');p.add_argument('--allow-project-go-delta',action='store_true');p.add_argument('--allow-local-standard-sums-delta',action='store_true');p.add_argument('--allow-go-trinity-delta',action='store_true');p.add_argument('--allow-lexical-blocks-delta',action='store_true');p.add_argument('--allow-project-source-import-delta',action='store_true');p.add_argument('--allow-checked-array-get-delta',action='store_true');p.add_argument('--allow-kotlin-import-delta',action='store_true');p.add_argument('--allow-guarded-dynamic-range-delta',action='store_true');p.add_argument('--allow-csharp-import-delta',action='store_true');p.add_argument('--allow-local-scalar-loans-delta',action='store_true');p.add_argument('--allow-swift-import-delta',action='store_true');p.add_argument('--allow-local-shared-reborrows-delta',action='store_true');p.add_argument('--allow-zig-import-delta',action='store_true');p.add_argument('--allow-scoped-scalar-loans-delta',action='store_true');p.add_argument('--allow-cpp-import-delta',action='store_true');p.add_argument('--allow-project-dependency-intent-delta',action='store_true');p.add_argument('--allow-terminal-branch-loans-delta',action='store_true');p.add_argument('--allow-wat-import-delta',action='store_true');p.add_argument('--allow-project-dependency-activation-delta',action='store_true');p.add_argument('--allow-project-source-import-rust-delta',action='store_true');p.add_argument('--allow-project-dependency-resolution-delta',action='store_true');p.add_argument('--allow-project-source-import-c-delta',action='store_true');p.add_argument('--allow-project-dependency-graph-resolution-delta',action='store_true');p.add_argument('--allow-project-python-delta',action='store_true');p.add_argument('--allow-project-dependency-graph-lock-delta',action='store_true');p.add_argument("--allow-project-python-trinity-delta",action="store_true");p.add_argument("--allow-package-metadata-delta",action="store_true");u=p.parse_args();u.report.write_text(json.dumps(qualify(u.genesis.resolve(),u.dur.resolve(),u.reference.resolve(),u.cc,u.rustc.resolve(),u.allow_task_flow_delta,u.reference_supports_project_morph,u.allow_async_source_delta,u.allow_project_morph_verify_delta,u.allow_scalar_match_delta,u.allow_project_trinity_delta,u.allow_comptime_calls_delta,u.allow_project_go_delta,u.allow_local_standard_sums_delta,u.allow_go_trinity_delta,u.allow_lexical_blocks_delta,u.allow_project_source_import_delta,u.allow_checked_array_get_delta,u.allow_kotlin_import_delta,u.allow_guarded_dynamic_range_delta,u.allow_csharp_import_delta,u.allow_local_scalar_loans_delta,u.allow_swift_import_delta,u.allow_local_shared_reborrows_delta,u.allow_zig_import_delta,u.allow_scoped_scalar_loans_delta,u.allow_cpp_import_delta,u.allow_project_dependency_intent_delta,u.allow_terminal_branch_loans_delta,u.allow_wat_import_delta,u.allow_project_dependency_activation_delta,u.allow_project_source_import_rust_delta,u.allow_project_dependency_resolution_delta,u.allow_project_source_import_c_delta,u.allow_project_dependency_graph_resolution_delta,u.allow_project_python_delta,u.allow_project_dependency_graph_lock_delta,allow_project_python_trinity_delta=u.allow_project_python_trinity_delta,allow_package_metadata_delta=u.allow_package_metadata_delta),indent=2)+'\n')
