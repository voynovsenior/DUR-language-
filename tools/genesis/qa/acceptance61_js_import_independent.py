#!/usr/bin/env python3
"""Independent actual Node/VM checks for bounded JSDoc JavaScript source imports; not proof."""
import argparse,collections,itertools,json,random,tempfile,subprocess
from pathlib import Path
import acceptance32 as a
from acceptance34 import checked_invoke
from acceptance46_registry import snap
from acceptance53_js_independent import exact_capability_append
MIN=-(1<<63);MAX=(1<<63)-1
SOURCE='''/** @param {bigint} n @param {bigint} mask @returns {bigint} */
function mix(n,mask) { return (n & mask) ^ (~mask | n); }
/** @param {boolean} p @param {boolean} q @param {bigint} n @param {bigint} m @returns {boolean} */
function predicate(p,q,n,m) { return p && (n <= m || !q) || q && n !== m; }
/** @param {boolean} flag @param {bigint} n @returns {bigint} */
function update(flag,n) {
 /** @type {bigint} */ let x=n;
 x ^= 31n;
 if(flag) { x &= -8n; } else { x |= 16n; }
 x ^= -1n;
 return x;
}
/** @returns {bigint} */
function exact() { /** @type {bigint} */ const x=-27n; /** @type {bigint} */ const y=5n; return (x/y)*7n + x%y; }
/** @returns {bigint} */
function main() { return 42n; }
'''
def oracle(n,ar,mut):
 if n=='mix':x,y=ar;return (x&y)^(~y|x)
 if n=='predicate':p,q,x,y=ar;return p and (x<=y or not q) or q and x!=y
 if n=='update':f,x=ar;x=(x|31) if mut else (x^31);x=x&-8 if f else x|16;return x^-1
 if n=='exact':return -37
 if n=='main':return 42
 raise AssertionError(n)
def qualify(dur,exe,ref,node,marker=False,reference_supports_js_import=False,allow_static_trait_dispatch_delta=False,allow_java_import_delta=False,allow_two_trait_methods_delta=False,new_export=None,allow_parallel_jobs_delta=False,allow_ts_import_delta=False,allow_task_flow_delta=False,allow_project_morph_delta=False,allow_async_source_delta=False,allow_project_morph_verify_delta=False,allow_scalar_match_delta=False,allow_project_trinity_delta=False,allow_comptime_calls_delta=False,allow_project_go_delta=False,allow_local_standard_sums_delta=False,allow_go_trinity_delta=False,allow_lexical_blocks_delta=False,allow_project_source_import_delta=False,allow_checked_array_get_delta=False,allow_kotlin_import_delta=False,allow_guarded_dynamic_range_delta=False,allow_csharp_import_delta=False,allow_local_scalar_loans_delta=False,allow_swift_import_delta=False,allow_local_shared_reborrows_delta=False,allow_zig_import_delta=False,allow_scoped_scalar_loans_delta=False,allow_cpp_import_delta=False,allow_project_dependency_intent_delta=False,allow_terminal_branch_loans_delta=False,allow_wat_import_delta=False,allow_project_dependency_activation_delta=False,allow_project_source_import_rust_delta=False,allow_project_dependency_resolution_delta=False,allow_project_source_import_c_delta=False,allow_project_dependency_graph_resolution_delta=False,allow_project_python_delta=False,allow_project_dependency_graph_lock_delta=False,allow_project_python_trinity_delta=False,allow_package_metadata_delta=False,allow_python_project_source_import_delta=False,allow_registry_metadata_delta=False,allow_project_javascript_delta=False,allow_project_typescript_delta=False):
 rng=random.Random(93845);counts=collections.Counter();edge=[MIN,MIN+1,-9007199254740993,-64,-1,0,1,2,63,64,9007199254740993,MAX-1,MAX];pairs=list(itertools.product(edge,repeat=2))+[(rng.randint(MIN,MAX),rng.randint(MIN,MAX)) for _ in range(50)]
 rows=[('mix',v) for v in pairs]+[('predicate',(p,q,*v)) for p,q in itertools.product((False,True),repeat=2) for v in pairs[::2]]+[('update',(p,x)) for p,x in itertools.product((False,True),edge+[rng.randint(MIN,MAX) for _ in range(32)])]+[('exact',()),('main',())]
 with tempfile.TemporaryDirectory() as td:
  root=Path(td)
  def typed(b,*args,reject=False):
   if not reject:return checked_invoke([b,'typed',*args],root)
   proc=subprocess.run([b,'typed',*args],cwd=root,capture_output=True,timeout=30)
   assert proc.returncode==1 and not proc.stdout and proc.stderr.startswith((b'DUR Genesis: ',b'DUR: Typed JS import ',b'DUR: Typed JS import:',b'DUR: output already exists',b'DUR: refusing to overwrite',b'DUR: File exists (os error 17)\n')), (args,proc.stderr)
   return proc.stderr
  ex,_=exact_capability_append(typed(ref,'capabilities'),new_export,allow_generic_marker_delta=marker,allow_js_import_delta=not reference_supports_js_import,allow_static_trait_dispatch_delta=allow_static_trait_dispatch_delta,allow_java_import_delta=allow_java_import_delta,allow_two_trait_methods_delta=allow_two_trait_methods_delta,allow_parallel_jobs_delta=allow_parallel_jobs_delta,allow_ts_import_delta=allow_ts_import_delta,allow_task_flow_delta=allow_task_flow_delta,allow_project_morph_delta=allow_project_morph_delta,allow_async_source_delta=allow_async_source_delta,allow_project_morph_verify_delta=allow_project_morph_verify_delta,allow_scalar_match_delta=allow_scalar_match_delta,allow_project_trinity_delta=allow_project_trinity_delta,allow_comptime_calls_delta=allow_comptime_calls_delta,allow_project_go_delta=allow_project_go_delta,allow_local_standard_sums_delta=allow_local_standard_sums_delta,allow_go_trinity_delta=allow_go_trinity_delta,allow_lexical_blocks_delta=allow_lexical_blocks_delta,allow_project_source_import_delta=allow_project_source_import_delta,allow_checked_array_get_delta=allow_checked_array_get_delta,allow_kotlin_import_delta=allow_kotlin_import_delta,allow_guarded_dynamic_range_delta=allow_guarded_dynamic_range_delta,allow_csharp_import_delta=allow_csharp_import_delta,allow_local_scalar_loans_delta=allow_local_scalar_loans_delta,allow_swift_import_delta=allow_swift_import_delta,allow_local_shared_reborrows_delta=allow_local_shared_reborrows_delta,allow_zig_import_delta=allow_zig_import_delta,allow_scoped_scalar_loans_delta=allow_scoped_scalar_loans_delta,allow_cpp_import_delta=allow_cpp_import_delta,allow_project_dependency_intent_delta=allow_project_dependency_intent_delta,allow_terminal_branch_loans_delta=allow_terminal_branch_loans_delta,allow_wat_import_delta=allow_wat_import_delta,allow_project_dependency_activation_delta=allow_project_dependency_activation_delta,allow_project_source_import_rust_delta=allow_project_source_import_rust_delta,allow_project_dependency_resolution_delta=allow_project_dependency_resolution_delta,allow_project_source_import_c_delta=allow_project_source_import_c_delta,allow_project_dependency_graph_resolution_delta=allow_project_dependency_graph_resolution_delta,allow_project_python_delta=allow_project_python_delta,allow_project_dependency_graph_lock_delta=allow_project_dependency_graph_lock_delta,allow_project_python_trinity_delta=allow_project_python_trinity_delta,allow_package_metadata_delta=allow_package_metadata_delta,allow_python_project_source_import_delta=allow_python_project_source_import_delta,allow_registry_metadata_delta=allow_registry_metadata_delta,allow_project_javascript_delta=allow_project_javascript_delta,allow_project_typescript_delta=allow_project_typescript_delta);assert typed(exe,'capabilities')==typed(dur,'capabilities')==ex
  for mut in (False,True):
   wd=root/str(mut);wd.mkdir();original=SOURCE.replace('x ^= 31n;','x |= 31n;') if mut else SOURCE;src=wd/'source.mjs';src.write_text(original);before=snap(wd)
   dst=wd/'forbidden.dur'
   if reference_supports_js_import:
    expected_source=typed(ref,'import-source',src,'--from','js');assert snap(wd)==before;counts['prior_js_import_exact']+=1
   else:
    typed(ref,'import-source',src,'--from','js','--out',dst,reject=True);assert snap(wd)==before;counts['prior_js_refused']+=1
   source=wd/'source.dur';source.write_bytes(typed(exe,'import-source',src,'--from','js'))
   if reference_supports_js_import:assert source.read_bytes()==expected_source
   for b in (exe,dur):
    for alias in ('js','javascript'):
     assert typed(b,'import-source',src,'--from',alias)==source.read_bytes();counts['deterministic_cli_alias']+=1
   wire=wd/'source.durir';wire.write_bytes(typed(exe,'ir',source));recovered=wd/'recover.dur';recovered.write_bytes(typed(exe,'recover',wire));assert a.structural(typed(exe,'ir',recovered))==a.structural(wire.read_bytes())
   export=wd/'export.mjs';export.write_bytes(typed(exe,'convert',wire,'--to','js'))
   names=sorted({n for n,_ in rows});data=json.dumps([[n,[z if type(z)is bool else str(z) for z in v]]for n,v in rows]);dispatch='const dispatch={'+','.join(names)+'};\n';body=dispatch+'for(const [n,v] of '+data+'){let x=dispatch[n](...v.map(y=>typeof y==="boolean"?y:BigInt(y)));console.log(typeof x==="bigint"?"i:"+x:String(x));}\n'
   wanted=[oracle(n,v,mut) for n,v in rows];changed=sum(oracle(n,v,False)!=w for(n,v),w in zip(rows,wanted));assert bool(changed)==mut
   def check(label,obs):
    assert len(obs)==len(wanted) and all(a.same(x,y)for x,y in zip(obs,wanted)),label
    counts[('mutant_' if mut else 'original_')+label]+=len(wanted)
    if mut:counts['expected_changes']+=changed
   for label,prefix in [('node_original',original),('node_reexport','import {'+','.join('dur_fn_'+n+' as '+n for n in names)+'} from "./export.mjs";')]:
    d=wd/(label+'.mjs');d.write_text(prefix+'\n'+body);res=checked_invoke([node,d],wd).decode().splitlines();check(label,[int(v[2:]) if v.startswith('i:') else v=='true' for v in res])
   for b,f in ((exe,source),(exe,wire),(exe,recovered),(dur,wire)):
    check('vm',[a.value(a.vm(b,f,a.Case(n,v,w)))for (n,v),w in zip(rows,wanted)])
   before=snap(wd)
   for b in (exe,dur):
    refused=subprocess.run([b,'typed','import',export,'--from','js','--ir',wire,'--out',dst],capture_output=True,timeout=30)
    assert refused.returncode==1 and not refused.stdout and (refused.stderr.startswith(b'DUR Genesis: ') or refused.stderr.startswith(b'DUR: usage: dur-genesis typed ir|check'))
    typed(b,'import-source',export,'--from','js','--out',dst,reject=True);typed(b,'import-source',src,'--from','js','--out',source,reject=True);assert snap(wd)==before;counts['no_write_metadata_wrapper_clobber']+=3
  header='/** @param {bigint} x @returns {bigint} */ function f(x){%s} /** @returns {bigint} */ function main(){return 42n;}'
  bad=['return x+1n;','return x**2n;','return x>>>0n;','return 1n/0n;','return 1n<<64n;','return x===2n;','return Number(x);','return 1;','return\n1n;','return +1n;','return x.valueOf();','return 0x10n;','return 1n && 2n;','return 1n | true;','return x++;','return -9223372036854775808n/-1n;','return 9223372036854775807n+1n;']
  for i,s in enumerate(bad):
   f=root/f'bad{i}.mjs';f.write_text(header%s);before=snap(root)
   for b in (exe,dur):typed(b,'import-source',f,'--from','javascript','--out',root/'no.dur',reject=True);assert snap(root)==before;counts['unsupported_no_write']+=1
 return dict(candidate_sha256=a.sha(exe.read_bytes()),dur_sha256=a.sha(dur.read_bytes()),reference_sha256=a.sha(ref.read_bytes()),node_sha256=a.sha(node.read_bytes()),node_version=subprocess.check_output([node,'--version']).decode().strip(),counts=dict(counts),proof=False,unexpected=0)
if __name__=='__main__':
 p=argparse.ArgumentParser()
 for n in ('dur','genesis','reference','node','report'):p.add_argument('--'+n,type=Path,required=True)
 p.add_argument('--allow-generic-marker-delta',action='store_true');p.add_argument('--reference-supports-js-import',action='store_true');p.add_argument('--allow-static-trait-dispatch-delta',action='store_true');p.add_argument('--allow-java-import-delta',action='store_true');p.add_argument('--allow-two-trait-methods-delta',action='store_true');p.add_argument('--new-export');p.add_argument('--allow-parallel-jobs-delta',action='store_true');p.add_argument('--allow-ts-import-delta',action='store_true');p.add_argument('--allow-task-flow-delta',action='store_true');p.add_argument('--allow-project-morph-delta',action='store_true');p.add_argument('--allow-async-source-delta',action='store_true');p.add_argument('--allow-project-morph-verify-delta',action='store_true');p.add_argument('--allow-scalar-match-delta',action='store_true');p.add_argument('--allow-project-trinity-delta',action='store_true');p.add_argument('--allow-comptime-calls-delta',action='store_true');p.add_argument('--allow-project-go-delta',action='store_true');p.add_argument('--allow-local-standard-sums-delta',action='store_true');p.add_argument('--allow-go-trinity-delta',action='store_true');p.add_argument('--allow-lexical-blocks-delta',action='store_true');p.add_argument('--allow-project-source-import-delta',action='store_true');p.add_argument('--allow-checked-array-get-delta',action='store_true');p.add_argument('--allow-kotlin-import-delta',action='store_true');p.add_argument('--allow-guarded-dynamic-range-delta',action='store_true');p.add_argument('--allow-csharp-import-delta',action='store_true');p.add_argument('--allow-local-scalar-loans-delta',action='store_true');p.add_argument('--allow-swift-import-delta',action='store_true');p.add_argument('--allow-local-shared-reborrows-delta',action='store_true');p.add_argument('--allow-zig-import-delta',action='store_true');p.add_argument('--allow-scoped-scalar-loans-delta',action='store_true');p.add_argument('--allow-cpp-import-delta',action='store_true');p.add_argument('--allow-project-dependency-intent-delta',action='store_true');p.add_argument('--allow-terminal-branch-loans-delta',action='store_true');p.add_argument('--allow-wat-import-delta',action='store_true');p.add_argument('--allow-project-dependency-activation-delta',action='store_true');p.add_argument('--allow-project-source-import-rust-delta',action='store_true');p.add_argument('--allow-project-dependency-resolution-delta',action='store_true');p.add_argument('--allow-project-source-import-c-delta',action='store_true');p.add_argument('--allow-project-dependency-graph-resolution-delta',action='store_true');p.add_argument('--allow-project-python-delta',action='store_true');p.add_argument('--allow-project-dependency-graph-lock-delta',action='store_true');p.add_argument("--allow-project-python-trinity-delta",action="store_true");p.add_argument("--allow-package-metadata-delta",action="store_true");p.add_argument("--allow-python-project-source-import-delta",action="store_true");p.add_argument("--allow-registry-metadata-delta",action="store_true");p.add_argument("--allow-project-javascript-delta",action="store_true");p.add_argument("--allow-project-typescript-delta",action="store_true");u=p.parse_args();u.report.write_text(json.dumps(qualify(*[getattr(u,n).resolve() for n in ('dur','genesis','reference','node')],u.allow_generic_marker_delta,u.reference_supports_js_import,u.allow_static_trait_dispatch_delta,u.allow_java_import_delta,u.allow_two_trait_methods_delta,u.new_export,u.allow_parallel_jobs_delta,u.allow_ts_import_delta,u.allow_task_flow_delta,u.allow_project_morph_delta,u.allow_async_source_delta,u.allow_project_morph_verify_delta,u.allow_scalar_match_delta,u.allow_project_trinity_delta,u.allow_comptime_calls_delta,u.allow_project_go_delta,u.allow_local_standard_sums_delta,u.allow_go_trinity_delta,u.allow_lexical_blocks_delta,u.allow_project_source_import_delta,u.allow_checked_array_get_delta,u.allow_kotlin_import_delta,u.allow_guarded_dynamic_range_delta,u.allow_csharp_import_delta,u.allow_local_scalar_loans_delta,u.allow_swift_import_delta,u.allow_local_shared_reborrows_delta,u.allow_zig_import_delta,u.allow_scoped_scalar_loans_delta,u.allow_cpp_import_delta,u.allow_project_dependency_intent_delta,u.allow_terminal_branch_loans_delta,u.allow_wat_import_delta,u.allow_project_dependency_activation_delta,u.allow_project_source_import_rust_delta,u.allow_project_dependency_resolution_delta,u.allow_project_source_import_c_delta,u.allow_project_dependency_graph_resolution_delta,u.allow_project_python_delta,u.allow_project_dependency_graph_lock_delta,allow_project_python_trinity_delta=u.allow_project_python_trinity_delta,allow_package_metadata_delta=u.allow_package_metadata_delta,allow_python_project_source_import_delta=u.allow_python_project_source_import_delta,allow_registry_metadata_delta=u.allow_registry_metadata_delta,allow_project_javascript_delta=u.allow_project_javascript_delta,allow_project_typescript_delta=u.allow_project_typescript_delta),indent=2)+'\n')
