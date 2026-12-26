#!/usr/bin/env python3
"""Independent actual Swift checked export and historical exact-byte qualification."""
import argparse,collections,itertools,json,random,tempfile,subprocess
from pathlib import Path
import acceptance32 as a
from acceptance34 import checked_invoke
from acceptance46_registry import snap
from acceptance60_csharp_independent import SOURCE, oracle, MIN, MAX, exact_capability_append

def atom(v):
 if type(v)is bool:return str(v).lower()
 if v==MIN:return 'Int64.min'
 if v==MAX:return 'Int64.max'
 return str(v)
def driver(rows):
 # Array loops ensure the host compiler doesn't specialize hundreds of duplicate expressions.
 declarations=[]
 for n in sorted({n for n,_ in rows}):
  ar=[v for name,v in rows if name==n]
  if not ar[0]:declarations.append('report { try dur_fn_'+n+'() }');continue
  types=['Bool' if type(v)is bool else 'Int64' for v in ar[0]]
  if len(types)==1:tt=types[0];vals='['+','.join(atom(v[0])for v in ar)+']';arg='row'
  else:tt='('+','.join(types)+')';vals='['+','.join('('+','.join(map(atom,v))+')'for v in ar)+']';arg=','.join('row.'+str(i)for i in range(len(types)))
  declarations.append('let data_'+n+':['+tt+'] = '+vals+'\nfor row in data_'+n+' { report { try dur_fn_'+n+'('+arg+') } }')
 return '''@main struct Driver {
 static func report<T>(_ body: () throws -> T) {
  do { let v=try body(); if let x=v as? Int64 { print("i:\\(x)") } else if let x=v as? Bool { print("b:\\(x)") } else { fatalError("bad type") } }
  catch let e as DurTrap { print("t:\\(e.rawValue)") }
  catch { fatalError("unexpected trap") }
 }
 static func main() {\n'''+ '\n'.join(declarations)+'\n}\n}\n'
def parse(s):
 k,v=s.split(':',1)
 if k=='i':return int(v)
 if k=='b':assert v in ('true','false');return v=='true'
 assert k=='t';return v
def qualify(exe,other,ref,swift,examples,allow_two_trait_methods_delta=False,archive=None,preverified_archive_sha256=None,reference_supports_swift=False,new_export=None,allow_parallel_jobs_delta=False,allow_ts_import_delta=False,allow_task_flow_delta=False,allow_project_morph_delta=False,allow_async_source_delta=False,allow_project_morph_verify_delta=False,allow_scalar_match_delta=False,allow_project_trinity_delta=False,allow_comptime_calls_delta=False,allow_project_go_delta=False,allow_local_standard_sums_delta=False,allow_go_trinity_delta=False,allow_lexical_blocks_delta=False,allow_project_source_import_delta=False,allow_checked_array_get_delta=False,allow_kotlin_import_delta=False,allow_guarded_dynamic_range_delta=False,allow_csharp_import_delta=False,allow_local_scalar_loans_delta=False,allow_swift_import_delta=False,allow_local_shared_reborrows_delta=False,allow_zig_import_delta=False,allow_scoped_scalar_loans_delta=False,allow_cpp_import_delta=False,allow_project_dependency_intent_delta=False,allow_terminal_branch_loans_delta=False,allow_wat_import_delta=False,allow_project_dependency_activation_delta=False,allow_project_source_import_rust_delta=False,allow_project_dependency_resolution_delta=False,allow_project_source_import_c_delta=False,allow_project_dependency_graph_resolution_delta=False,allow_project_python_delta=False,allow_project_dependency_graph_lock_delta=False,allow_project_python_trinity_delta=False,allow_package_metadata_delta=False,allow_python_project_source_import_delta=False,allow_registry_metadata_delta=False,allow_project_javascript_delta=False):
 counts=collections.Counter();rng=random.Random(53441)
 version=subprocess.check_output([swift,'--version']).decode().strip();assert 'Swift version 6.2.3' in version,version
 pins={swift:'9f3f9b90c97f25a4038d4988ba886a794ee735f556cad10b94cbf8d39d4b6ba5',swift.parent/'swift-frontend':'5028a44502bcc4d9e0085797fc502322c446bf4108936266a5503fe25e0fbfbc',swift.parent.parent/'lib/swift/linux/libswiftCore.so':'a01acc1b67ce1474487279ca72da8e814929d6f19dc6446020e5a558deb46329',swift.parent/'clang':'93c1194cde7368acc5486a9627f46d12f0f410063f21d3964f3dc459c3277f48'}
 assert all(a.sha(f.read_bytes())==h for f,h in pins.items())
 import hashlib
 assert (archive is None)!=(preverified_archive_sha256 is None),'exactly one archive verification mode'
 if archive:
  with archive.open('rb') as raw:archive_sha=hashlib.file_digest(raw,'sha256').hexdigest()
  archive_mode='actual-archive-hashed-before-test'
 else:
  archive_sha=preverified_archive_sha256;archive_mode='previously-hashed-authenticated-archive-removed-for-storage'
 assert archive_sha=='d47b7416f68e75b3b8ed538c939dc6e5a9e9a8de2d605389661d2ef31e75b772'
 edge=[MIN,MIN+1,-9007199254740993,-64,-1,0,1,2,63,64,9007199254740993,MAX-1,MAX];pairs=list(itertools.product(edge,repeat=2))+[(rng.randint(MIN,MAX),rng.randint(MIN,MAX))for _ in range(14)]
 rows=[(name,p)for p in pairs[::2]for name in ('blend','ordering','remshift','right')];rows +=[(name,(flag,*p))for p in pairs[::3]for flag in (False,True)for name in ('guarded','guardor','choose')];rows +=[('mixed',(x,f))for x,f in itertools.product(edge,(False,True))]+[('main',())];rows.sort(key=lambda t:t[0])
 with tempfile.TemporaryDirectory() as d:
  wd=Path(d); common=[swift,'-swift-version','6','-warnings-as-errors','-module-cache-path',wd/'cache']
  def typed(b,*args,reject=False):return checked_invoke([b,'typed',*args],wd,reject=reject)
  previous=typed(ref,'capabilities')
  if reference_supports_swift:
   expected,old_targets=exact_capability_append(previous,new_export,allow_two_trait_methods_delta=allow_two_trait_methods_delta,allow_parallel_jobs_delta=allow_parallel_jobs_delta,allow_ts_import_delta=allow_ts_import_delta,allow_task_flow_delta=allow_task_flow_delta,allow_project_morph_delta=allow_project_morph_delta,allow_async_source_delta=allow_async_source_delta,allow_project_morph_verify_delta=allow_project_morph_verify_delta,allow_scalar_match_delta=allow_scalar_match_delta,allow_project_trinity_delta=allow_project_trinity_delta,allow_comptime_calls_delta=allow_comptime_calls_delta,allow_project_go_delta=allow_project_go_delta,allow_local_standard_sums_delta=allow_local_standard_sums_delta,allow_go_trinity_delta=allow_go_trinity_delta,allow_lexical_blocks_delta=allow_lexical_blocks_delta,allow_project_source_import_delta=allow_project_source_import_delta,allow_checked_array_get_delta=allow_checked_array_get_delta,allow_kotlin_import_delta=allow_kotlin_import_delta,allow_guarded_dynamic_range_delta=allow_guarded_dynamic_range_delta,allow_csharp_import_delta=allow_csharp_import_delta,allow_local_scalar_loans_delta=allow_local_scalar_loans_delta,allow_swift_import_delta=allow_swift_import_delta,allow_local_shared_reborrows_delta=allow_local_shared_reborrows_delta,allow_zig_import_delta=allow_zig_import_delta,allow_scoped_scalar_loans_delta=allow_scoped_scalar_loans_delta,allow_cpp_import_delta=allow_cpp_import_delta,allow_project_dependency_intent_delta=allow_project_dependency_intent_delta,allow_terminal_branch_loans_delta=allow_terminal_branch_loans_delta,allow_wat_import_delta=allow_wat_import_delta,allow_project_dependency_activation_delta=allow_project_dependency_activation_delta,allow_project_source_import_rust_delta=allow_project_source_import_rust_delta,allow_project_dependency_resolution_delta=allow_project_dependency_resolution_delta,allow_project_source_import_c_delta=allow_project_source_import_c_delta,allow_project_dependency_graph_resolution_delta=allow_project_dependency_graph_resolution_delta,allow_project_python_delta=allow_project_python_delta,allow_project_dependency_graph_lock_delta=allow_project_dependency_graph_lock_delta,allow_project_python_trinity_delta=allow_project_python_trinity_delta,allow_package_metadata_delta=allow_package_metadata_delta,allow_python_project_source_import_delta=allow_python_project_source_import_delta,allow_registry_metadata_delta=allow_registry_metadata_delta,allow_project_javascript_delta=allow_project_javascript_delta);assert 'swift' in old_targets
  else:
   assert new_export is None
   expected,old_targets=exact_capability_append(previous,'swift',allow_two_trait_methods_delta=allow_two_trait_methods_delta,allow_parallel_jobs_delta=allow_parallel_jobs_delta,allow_ts_import_delta=allow_ts_import_delta,allow_task_flow_delta=allow_task_flow_delta,allow_project_morph_delta=allow_project_morph_delta,allow_async_source_delta=allow_async_source_delta,allow_project_morph_verify_delta=allow_project_morph_verify_delta,allow_scalar_match_delta=allow_scalar_match_delta,allow_project_trinity_delta=allow_project_trinity_delta,allow_comptime_calls_delta=allow_comptime_calls_delta,allow_project_go_delta=allow_project_go_delta,allow_local_standard_sums_delta=allow_local_standard_sums_delta,allow_go_trinity_delta=allow_go_trinity_delta,allow_lexical_blocks_delta=allow_lexical_blocks_delta,allow_project_source_import_delta=allow_project_source_import_delta,allow_checked_array_get_delta=allow_checked_array_get_delta,allow_kotlin_import_delta=allow_kotlin_import_delta,allow_guarded_dynamic_range_delta=allow_guarded_dynamic_range_delta,allow_csharp_import_delta=allow_csharp_import_delta,allow_local_scalar_loans_delta=allow_local_scalar_loans_delta,allow_swift_import_delta=allow_swift_import_delta,allow_local_shared_reborrows_delta=allow_local_shared_reborrows_delta,allow_zig_import_delta=allow_zig_import_delta,allow_scoped_scalar_loans_delta=allow_scoped_scalar_loans_delta,allow_cpp_import_delta=allow_cpp_import_delta,allow_project_dependency_intent_delta=allow_project_dependency_intent_delta,allow_terminal_branch_loans_delta=allow_terminal_branch_loans_delta,allow_wat_import_delta=allow_wat_import_delta,allow_project_dependency_activation_delta=allow_project_dependency_activation_delta,allow_project_source_import_rust_delta=allow_project_source_import_rust_delta,allow_project_dependency_resolution_delta=allow_project_dependency_resolution_delta,allow_project_source_import_c_delta=allow_project_source_import_c_delta,allow_project_dependency_graph_resolution_delta=allow_project_dependency_graph_resolution_delta,allow_project_python_delta=allow_project_python_delta,allow_project_dependency_graph_lock_delta=allow_project_dependency_graph_lock_delta,allow_project_python_trinity_delta=allow_project_python_trinity_delta,allow_package_metadata_delta=allow_package_metadata_delta,allow_python_project_source_import_delta=allow_python_project_source_import_delta,allow_registry_metadata_delta=allow_registry_metadata_delta,allow_project_javascript_delta=allow_project_javascript_delta)
  assert typed(exe,'capabilities')==typed(other,'capabilities')==expected
  assert checked_invoke([ref,'capabilities'],wd)==checked_invoke([exe,'capabilities'],wd)
  for p in sorted(examples.glob('typed*.dur')):
   old=subprocess.run([ref,'typed','ir',p],capture_output=True,timeout=30)
   if old.returncode:continue
   assert typed(exe,'ir',p)==old.stdout;counts['prior_wire_exact']+=1
   for lang in old_targets:assert typed(exe,'convert',p,'--to',lang)==typed(ref,'convert',p,'--to',lang);counts['prior_exports_exact']+=1
  for mut in (False,True):
   root=wd/str(mut);root.mkdir();src=root/'source.dur';src.write_text(SOURCE.replace('return (a^b)&-1','return (a|b)&-1')if mut else SOURCE)
   wire=root/'source.durir';wire.write_bytes(typed(exe,'ir',src));assert typed(ref,'ir',src)==wire.read_bytes()
   code=root/'DurProgram.swift';code.write_bytes(typed(exe,'convert',wire,'--to','swift'))
   for b in (exe,other):
    for f in (src,wire):assert typed(b,'convert',f,'--to','swift')==code.read_bytes();counts['deterministic_same_export']+=1
   recovered=root/'recovered.dur';recovered.write_bytes(typed(exe,'recover',wire));assert a.structural(typed(exe,'ir',recovered))==a.structural(wire.read_bytes())
   standalone=root/'standalone';checked_invoke([*common,'-parse-as-library',code,'-o',standalone],root);assert checked_invoke([standalone],root)==b'42\n';counts['standalone']+=1
   wants=[oracle(n,p,mut)for n,p in rows];changed=sum(not a.same(x,oracle(n,p,False))for(n,p),x in zip(rows,wants));assert bool(changed)==mut
   def check(label,obs):
    assert len(obs)==len(wants) and all(a.same(x,y)for x,y in zip(obs,wants)),(label,[(x,y)for x,y in zip(obs,wants)if not a.same(x,y)][:10]);counts[('mutant_'if mut else 'original_')+label]+=len(wants)
    if mut:counts['expected_changes']+=changed
   d=root/'Driver.swift';d.write_text(driver(rows))
   for opt in ('-Onone','-O'):
    native=root/('Driver'+opt);checked_invoke([*common,'-D','DUR_LIBRARY','-parse-as-library',opt,code,d,'-o',native],root);check('swift'+opt,[parse(v)for v in checked_invoke([native],root).decode().splitlines()])
   for b,f in ((exe,src),(exe,wire),(exe,recovered),(ref,src)):check('vm',[a.value(a.vm(b,f,a.Case(n,p,w)))for (n,p),w in zip(rows,wants)])
   for i,e in enumerate(['let _ = try dur_fn_blend(true,1)','let _ = try dur_fn_blend(1)','let _ = try dur_fn_blend(1,2,3)','let v:Bool = try dur_fn_blend(1,2); _ = v']):
    bad=root/'Bad.swift';bad.write_text('@main struct Bad {static func main() throws { '+e+'; }}');dest=root/f'no{i}';r=subprocess.run([*common,'-D','DUR_LIBRARY','-parse-as-library',code,bad,'-o',dest],capture_output=True,timeout=120);assert r.returncode!=0 and not dest.exists() and b'error:' in r.stderr and any(x in r.stderr for x in (b'cannot convert value',b'missing argument',b'extra argument',b'no exact matches',b'cannot be used as a boolean')),(e,r.stderr);counts['compile_fail']+=1
   before=snap(root)
   for mode in ('import-source','import'):
    dest=root/'bad.dur';args=[mode,code,'--from','swift',*(['--ir',wire]if mode=='import'else []),'--out',dest];typed(exe,*args,reject=True);assert before==snap(root);counts['no_write_import_refusal']+=1
   typed(exe,'convert',wire,'--to','swift','--out',code,reject=True);assert before==snap(root);counts['no_clobber']+=1
   if reference_supports_swift:assert typed(ref,'convert',wire,'--to','swift')==code.read_bytes();counts['prior_swift_exact']+=1
   else:typed(ref,'convert',wire,'--to','swift','--out',root/'old.swift',reject=True);assert not (root/'old.swift').exists();counts['old_target_refused']+=1
 report=dict(candidate_sha256=a.sha(exe.read_bytes()),dur_sha256=a.sha(other.read_bytes()),reference_sha256=a.sha(ref.read_bytes()),swiftc_sha256=a.sha(swift.read_bytes()),swift_version=version,tool_pins={str(f.name):h for f,h in pins.items()},counts=dict(counts),proof=False,unexpected=0)
 report['swift_archive_sha256']=archive_sha;report['swift_archive_verification_mode']=archive_mode
 return report
if __name__=='__main__':
 p=argparse.ArgumentParser()
 for n in ('dur','genesis','reference','swiftc','examples-dir','report'):p.add_argument('--'+n,type=Path,required=True)
 g=p.add_mutually_exclusive_group(required=True);g.add_argument('--archive',type=Path);g.add_argument('--preverified-archive-sha256');p.add_argument('--allow-two-trait-methods-delta',action='store_true');p.add_argument('--reference-supports-swift',action='store_true');p.add_argument('--new-export');p.add_argument('--allow-parallel-jobs-delta',action='store_true');p.add_argument('--allow-ts-import-delta',action='store_true');p.add_argument('--allow-task-flow-delta',action='store_true');p.add_argument('--allow-project-morph-delta',action='store_true');p.add_argument('--allow-async-source-delta',action='store_true');p.add_argument('--allow-project-morph-verify-delta',action='store_true');p.add_argument('--allow-scalar-match-delta',action='store_true');p.add_argument('--allow-project-trinity-delta',action='store_true');p.add_argument('--allow-comptime-calls-delta',action='store_true');p.add_argument('--allow-project-go-delta',action='store_true');p.add_argument('--allow-local-standard-sums-delta',action='store_true');p.add_argument('--allow-go-trinity-delta',action='store_true');p.add_argument('--allow-lexical-blocks-delta',action='store_true');p.add_argument('--allow-project-source-import-delta',action='store_true');p.add_argument('--allow-checked-array-get-delta',action='store_true');p.add_argument('--allow-kotlin-import-delta',action='store_true');p.add_argument('--allow-guarded-dynamic-range-delta',action='store_true');p.add_argument('--allow-csharp-import-delta',action='store_true');p.add_argument('--allow-local-scalar-loans-delta',action='store_true');p.add_argument('--allow-swift-import-delta',action='store_true');p.add_argument('--allow-local-shared-reborrows-delta',action='store_true');p.add_argument('--allow-zig-import-delta',action='store_true');p.add_argument('--allow-scoped-scalar-loans-delta',action='store_true');p.add_argument('--allow-cpp-import-delta',action='store_true');p.add_argument('--allow-project-dependency-intent-delta',action='store_true');p.add_argument('--allow-terminal-branch-loans-delta',action='store_true');p.add_argument('--allow-wat-import-delta',action='store_true');p.add_argument('--allow-project-dependency-activation-delta',action='store_true');p.add_argument('--allow-project-source-import-rust-delta',action='store_true');p.add_argument('--allow-project-dependency-resolution-delta',action='store_true');p.add_argument('--allow-project-source-import-c-delta',action='store_true');p.add_argument('--allow-project-dependency-graph-resolution-delta',action='store_true');p.add_argument('--allow-project-python-delta',action='store_true');p.add_argument('--allow-project-dependency-graph-lock-delta',action='store_true');p.add_argument("--allow-project-python-trinity-delta",action="store_true");p.add_argument("--allow-package-metadata-delta",action="store_true");p.add_argument("--allow-python-project-source-import-delta",action="store_true");p.add_argument("--allow-registry-metadata-delta",action="store_true");p.add_argument("--allow-project-javascript-delta",action="store_true");u=p.parse_args();u.report.write_text(json.dumps(qualify(u.genesis.resolve(),u.dur.resolve(),u.reference.resolve(),u.swiftc.absolute(),u.examples_dir.resolve(),u.allow_two_trait_methods_delta,u.archive,u.preverified_archive_sha256,u.reference_supports_swift,u.new_export,u.allow_parallel_jobs_delta,u.allow_ts_import_delta,u.allow_task_flow_delta,u.allow_project_morph_delta,u.allow_async_source_delta,u.allow_project_morph_verify_delta,u.allow_scalar_match_delta,u.allow_project_trinity_delta,u.allow_comptime_calls_delta,u.allow_project_go_delta,u.allow_local_standard_sums_delta,u.allow_go_trinity_delta,u.allow_lexical_blocks_delta,u.allow_project_source_import_delta,u.allow_checked_array_get_delta,u.allow_kotlin_import_delta,u.allow_guarded_dynamic_range_delta,u.allow_csharp_import_delta,u.allow_local_scalar_loans_delta,u.allow_swift_import_delta,u.allow_local_shared_reborrows_delta,u.allow_zig_import_delta,u.allow_scoped_scalar_loans_delta,u.allow_cpp_import_delta,u.allow_project_dependency_intent_delta,u.allow_terminal_branch_loans_delta,u.allow_wat_import_delta,u.allow_project_dependency_activation_delta,u.allow_project_source_import_rust_delta,u.allow_project_dependency_resolution_delta,u.allow_project_source_import_c_delta,u.allow_project_dependency_graph_resolution_delta,u.allow_project_python_delta,u.allow_project_dependency_graph_lock_delta,allow_project_python_trinity_delta=u.allow_project_python_trinity_delta,allow_package_metadata_delta=u.allow_package_metadata_delta,allow_python_project_source_import_delta=u.allow_python_project_source_import_delta,allow_registry_metadata_delta=u.allow_registry_metadata_delta,allow_project_javascript_delta=u.allow_project_javascript_delta),indent=2)+'\n')
