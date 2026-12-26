#!/usr/bin/env python3
"""Independent read-only pinned Morph project regeneration verification, not authentication or proof."""
import argparse,collections,hashlib,json,shutil,tempfile,subprocess
from pathlib import Path
from acceptance46_registry import snap
from acceptance53_js_independent import exact_capability_append

def digest(f):return hashlib.sha256(f.read_bytes()).hexdigest()
def qualify(exe,dur,ref,allow_async_source_delta=False,reference_supports_project_verify=False,allow_scalar_match_delta=False,allow_project_trinity_delta=False,allow_comptime_calls_delta=False,allow_project_go_delta=False,allow_local_standard_sums_delta=False,allow_go_trinity_delta=False,allow_lexical_blocks_delta=False,allow_project_source_import_delta=False,allow_checked_array_get_delta=False,allow_kotlin_import_delta=False,allow_guarded_dynamic_range_delta=False,allow_csharp_import_delta=False,allow_local_scalar_loans_delta=False,allow_swift_import_delta=False,allow_local_shared_reborrows_delta=False,allow_zig_import_delta=False,allow_scoped_scalar_loans_delta=False,allow_cpp_import_delta=False,allow_project_dependency_intent_delta=False,allow_terminal_branch_loans_delta=False,allow_wat_import_delta=False,allow_project_dependency_activation_delta=False,allow_project_source_import_rust_delta=False,allow_project_dependency_resolution_delta=False,allow_project_source_import_c_delta=False,allow_project_dependency_graph_resolution_delta=False,allow_project_python_delta=False,allow_project_dependency_graph_lock_delta=False,allow_project_python_trinity_delta=False,allow_package_metadata_delta=False):
 counts=collections.Counter();pins=[digest(x)for x in(exe,dur,ref)]
 with tempfile.TemporaryDirectory()as td:
  root=Path(td)
  def call(b,*args,reject=False):
   p=subprocess.run([b,'typed',*args],cwd=root,capture_output=True,timeout=60)
   if reject:assert p.returncode!=0 and not p.stdout and p.stderr,(args,p.returncode,p.stdout,p.stderr)
   else:assert p.returncode==0 and not p.stderr,(args,p.returncode,p.stdout,p.stderr)
   return p.stdout
  expected,_=exact_capability_append(call(ref,'capabilities'),None,allow_async_source_delta=allow_async_source_delta,allow_project_morph_verify_delta=not reference_supports_project_verify,allow_scalar_match_delta=allow_scalar_match_delta,allow_project_trinity_delta=allow_project_trinity_delta,allow_comptime_calls_delta=allow_comptime_calls_delta,allow_project_go_delta=allow_project_go_delta,allow_local_standard_sums_delta=allow_local_standard_sums_delta,allow_go_trinity_delta=allow_go_trinity_delta,allow_lexical_blocks_delta=allow_lexical_blocks_delta,allow_project_source_import_delta=allow_project_source_import_delta,allow_checked_array_get_delta=allow_checked_array_get_delta,allow_kotlin_import_delta=allow_kotlin_import_delta,allow_guarded_dynamic_range_delta=allow_guarded_dynamic_range_delta,allow_csharp_import_delta=allow_csharp_import_delta,allow_local_scalar_loans_delta=allow_local_scalar_loans_delta,allow_swift_import_delta=allow_swift_import_delta,allow_local_shared_reborrows_delta=allow_local_shared_reborrows_delta,allow_zig_import_delta=allow_zig_import_delta,allow_scoped_scalar_loans_delta=allow_scoped_scalar_loans_delta,allow_cpp_import_delta=allow_cpp_import_delta,allow_project_dependency_intent_delta=allow_project_dependency_intent_delta,allow_terminal_branch_loans_delta=allow_terminal_branch_loans_delta,allow_wat_import_delta=allow_wat_import_delta,allow_project_dependency_activation_delta=allow_project_dependency_activation_delta,allow_project_source_import_rust_delta=allow_project_source_import_rust_delta,allow_project_dependency_resolution_delta=allow_project_dependency_resolution_delta,allow_project_source_import_c_delta=allow_project_source_import_c_delta,allow_project_dependency_graph_resolution_delta=allow_project_dependency_graph_resolution_delta,allow_project_python_delta=allow_project_python_delta,allow_project_dependency_graph_lock_delta=allow_project_dependency_graph_lock_delta,allow_project_python_trinity_delta=allow_project_python_trinity_delta,allow_package_metadata_delta=allow_package_metadata_delta);assert call(exe,'capabilities')==call(dur,'capabilities')==expected
  for version in (2,3):
   p=root/f'p{version}';p.mkdir();manifest=p/'dur.project';src=p/'main.dur';util=p/'math-util.dur';module='int f(int x){mut int y=x;if(x>0){y^=3;}else{y^=1;}return y;}\n';entry='int main(){return f(41);}\n'
   manifest.write_text(f'DURPROJECT {version}\nname morphqa\nversion 0.1.0\nprofile typed\nentry main.dur\n'+('module math-util.dur\n'if version==3 else ''));src.write_text(entry if version==3 else module+entry)
   if version==3:util.write_text(module)
   for op in ('lock','build'):call(ref,'project',op,p)
   lock=p/'dur.lock';artifact=p/'project.durir';pin=digest(lock);frozen=snap(p)
   for target in ('c','rust'):
    out=root/f'out{version}-{target}';old_report=call(ref,'project','convert',p,'--to',target,'--lock-sha256',pin,'--into',out);old_bytes={f.name:f.read_bytes()for f in out.iterdir()};assert (out/'morph.json').read_bytes()==old_report
    args=['project','verify-morph',p,'--to',target,'--lock-sha256',pin,'--target-dir',out];before=snap(root)
    if reference_supports_project_verify:old_verification=call(ref,*args);assert snap(root)==before
    else:call(ref,*args,reject=True);assert snap(root)==before;counts['prior_verify_refused']+=1
    def verify(b):
     before=snap(root);raw=call(b,*args);assert snap(root)==before;report=json.loads(raw);assert report['target']==target and report['lock_sha256']==pin and report['morph_manifest_sha256']==digest(out/'morph.json')
     assert report['verified'] is True and report['exact_membership'] is True and report['executed'] is False and report['proof'] is False and report['wrote_files'] is False
     assert report['export']==json.loads(old_report) and report['file_count']==len(old_bytes) and report['total_bytes']==sum(map(len,old_bytes.values()));assert {m['file']for m in report['members']}==set(old_bytes)
     for m in report['members']:f=out/m['file'];assert m['bytes']==f.stat().st_size and m['sha256']==digest(f);counts['member_hash_recomputed']+=1
     counts['read_only_verified']+=1;return raw
    verified=verify(exe);assert verified==verify(dur);counts['both_cli_exact']+=1
    if reference_supports_project_verify:assert verified==old_verification;counts['prior_project_verify_exact']+=1
    # Candidate converter must still produce exact prior bytes, not just matching metadata.
    duplicate=root/(out.name+'-current');report=call(exe,'project','convert',p,'--to',target,'--lock-sha256',pin,'--into',duplicate);assert report==old_report and {f.name:f.read_bytes()for f in duplicate.iterdir()}==old_bytes;counts['prior_export_bytes_exact']+=1
    def refuse(label,override=None):
     before=snap(root)
     for b in (exe,dur):call(b,*(args if override is None else override),reject=True);assert snap(root)==before;counts[label]+=1
    refuse('bad_pin_no_write',args[:-4]+['--lock-sha256','0'*64,'--target-dir',out])
    member=next(f for f in old_bytes if f.startswith('unit_00_'));f=out/member;meta=out/'morph.json';original=f.read_bytes();changed=original.replace(b'41',b'40',1);assert changed!=original and len(changed)==len(original);f.write_bytes(changed);refuse('same_size_code_tamper_no_write')
    # Attacker updates the claimed member digest consistently; canonical regeneration still rejects.
    forged=json.loads(old_report)
    for row in forged['outputs']:
     if row['file']==member:row['sha256']=digest(f)
    meta.write_text(json.dumps(forged,separators=(',',':'))+'\n');refuse('repinned_metadata_tamper_no_write');f.write_bytes(original);meta.write_bytes(old_report)
    meta.write_bytes(old_report+b'\n');refuse('metadata_noncanonical_no_write');meta.write_bytes(old_report)
    f.unlink();refuse('missing_member_no_write');f.write_bytes(original)
    extra=out/'dur-program';extra.write_bytes(b'not an executable');refuse('extra_build_product_no_write');extra.unlink();extra.mkdir();refuse('extra_directory_no_write');extra.rmdir()
    backing=root/(out.name+'-backing');backing.write_bytes(original);f.unlink();f.symlink_to(backing);refuse('symlink_member_no_write');f.unlink();f.write_bytes(original)
    alias=root/(out.name+'-link');alias.symlink_to(out,target_is_directory=True);refuse('symlink_target_no_write',args[:-1]+[alias]);alias.unlink()
    before_src=src.read_bytes();src.write_bytes(before_src+b'\n');refuse('stale_source_no_write');src.write_bytes(before_src)
    before_ir=artifact.read_bytes();artifact.write_bytes(before_ir+b'\n');refuse('tampered_artifact_no_write');artifact.write_bytes(before_ir)
    before_lock=lock.read_bytes();lock.write_bytes(before_lock+b'\n');refuse('tampered_lock_no_write');lock.write_bytes(before_lock)
    assert {f.name:f.read_bytes()for f in out.iterdir()}==old_bytes;assert verify(exe)==verify(dur);counts['restored_exact']+=1
 assert [digest(x)for x in(exe,dur,ref)]==pins
 return dict(candidate_sha256=pins[0],dur_sha256=pins[1],reference_sha256=pins[2],counts=dict(counts),proof=False,unexpected=0)
if __name__=='__main__':
 p=argparse.ArgumentParser()
 for n in ('dur','genesis','reference','report'):p.add_argument('--'+n,type=Path,required=True)
 p.add_argument('--allow-async-source-delta',action='store_true');p.add_argument('--reference-supports-project-verify',action='store_true');p.add_argument('--allow-scalar-match-delta',action='store_true');p.add_argument('--allow-project-trinity-delta',action='store_true');p.add_argument('--allow-comptime-calls-delta',action='store_true');p.add_argument('--allow-project-go-delta',action='store_true');p.add_argument('--allow-local-standard-sums-delta',action='store_true');p.add_argument('--allow-go-trinity-delta',action='store_true');p.add_argument('--allow-lexical-blocks-delta',action='store_true');p.add_argument('--allow-project-source-import-delta',action='store_true');p.add_argument('--allow-checked-array-get-delta',action='store_true');p.add_argument('--allow-kotlin-import-delta',action='store_true');p.add_argument('--allow-guarded-dynamic-range-delta',action='store_true');p.add_argument('--allow-csharp-import-delta',action='store_true');p.add_argument('--allow-local-scalar-loans-delta',action='store_true');p.add_argument('--allow-swift-import-delta',action='store_true');p.add_argument('--allow-local-shared-reborrows-delta',action='store_true');p.add_argument('--allow-zig-import-delta',action='store_true');p.add_argument('--allow-scoped-scalar-loans-delta',action='store_true');p.add_argument('--allow-cpp-import-delta',action='store_true');p.add_argument('--allow-project-dependency-intent-delta',action='store_true');p.add_argument('--allow-terminal-branch-loans-delta',action='store_true');p.add_argument('--allow-wat-import-delta',action='store_true');p.add_argument('--allow-project-dependency-activation-delta',action='store_true');p.add_argument('--allow-project-source-import-rust-delta',action='store_true');p.add_argument('--allow-project-dependency-resolution-delta',action='store_true');p.add_argument('--allow-project-source-import-c-delta',action='store_true');p.add_argument('--allow-project-dependency-graph-resolution-delta',action='store_true');p.add_argument('--allow-project-python-delta',action='store_true');p.add_argument('--allow-project-dependency-graph-lock-delta',action='store_true');p.add_argument("--allow-project-python-trinity-delta",action="store_true");p.add_argument("--allow-package-metadata-delta",action="store_true");u=p.parse_args();u.report.write_text(json.dumps(qualify(u.genesis.resolve(),u.dur.resolve(),u.reference.resolve(),u.allow_async_source_delta,u.reference_supports_project_verify,u.allow_scalar_match_delta,u.allow_project_trinity_delta,u.allow_comptime_calls_delta,u.allow_project_go_delta,u.allow_local_standard_sums_delta,u.allow_go_trinity_delta,u.allow_lexical_blocks_delta,u.allow_project_source_import_delta,u.allow_checked_array_get_delta,u.allow_kotlin_import_delta,u.allow_guarded_dynamic_range_delta,u.allow_csharp_import_delta,u.allow_local_scalar_loans_delta,u.allow_swift_import_delta,u.allow_local_shared_reborrows_delta,u.allow_zig_import_delta,u.allow_scoped_scalar_loans_delta,u.allow_cpp_import_delta,u.allow_project_dependency_intent_delta,u.allow_terminal_branch_loans_delta,u.allow_wat_import_delta,u.allow_project_dependency_activation_delta,u.allow_project_source_import_rust_delta,u.allow_project_dependency_resolution_delta,u.allow_project_source_import_c_delta,u.allow_project_dependency_graph_resolution_delta,u.allow_project_python_delta,u.allow_project_dependency_graph_lock_delta,allow_project_python_trinity_delta=u.allow_project_python_trinity_delta,allow_package_metadata_delta=u.allow_package_metadata_delta),indent=2)+'\n')
