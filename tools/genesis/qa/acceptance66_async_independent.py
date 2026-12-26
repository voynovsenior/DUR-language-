#!/usr/bin/env python3
"""Independent structured async source lowering and exact prior task-flow comparison."""
import argparse,collections,random,tempfile,subprocess,json,hashlib
from pathlib import Path
from acceptance46_registry import snap
from acceptance53_js_independent import exact_capability_append
from acceptance65_flow_independent import SOURCE,TYPES,MIN,MAX,dep,token

def digest(f):return hashlib.sha256(f.read_bytes()).hexdigest()
def qualify(exe,dur,ref,allow_project_morph_verify_delta=False,reference_supports_async_source=False,allow_scalar_match_delta=False,allow_project_trinity_delta=False,allow_comptime_calls_delta=False,allow_project_go_delta=False,allow_local_standard_sums_delta=False,allow_go_trinity_delta=False,allow_lexical_blocks_delta=False,allow_project_source_import_delta=False,allow_checked_array_get_delta=False,allow_kotlin_import_delta=False,allow_guarded_dynamic_range_delta=False,allow_csharp_import_delta=False,allow_local_scalar_loans_delta=False,allow_swift_import_delta=False,allow_local_shared_reborrows_delta=False,allow_zig_import_delta=False,allow_scoped_scalar_loans_delta=False,allow_cpp_import_delta=False,allow_project_dependency_intent_delta=False,allow_terminal_branch_loans_delta=False,allow_wat_import_delta=False,allow_project_dependency_activation_delta=False,allow_project_source_import_rust_delta=False,allow_project_dependency_resolution_delta=False,allow_project_source_import_c_delta=False,allow_project_dependency_graph_resolution_delta=False,allow_project_python_delta=False,allow_project_dependency_graph_lock_delta=False):
 counts=collections.Counter();rng=random.Random(66203);pins=[digest(x)for x in(exe,dur,ref)]
 with tempfile.TemporaryDirectory()as td:
  root=Path(td)
  def call(b,*args,reject=False):
   p=subprocess.run([b,'typed',*args],cwd=root,capture_output=True,timeout=60)
   if reject:assert p.returncode!=0 and not p.stdout and p.stderr,(args,p.returncode,p.stdout,p.stderr)
   else:assert p.returncode==0 and not p.stderr,(args,p.returncode,p.stdout,p.stderr)
   return p.stdout
  expected,_=exact_capability_append(call(ref,'capabilities'),None,allow_async_source_delta=not reference_supports_async_source,allow_project_morph_verify_delta=allow_project_morph_verify_delta,allow_scalar_match_delta=allow_scalar_match_delta,allow_project_trinity_delta=allow_project_trinity_delta,allow_comptime_calls_delta=allow_comptime_calls_delta,allow_project_go_delta=allow_project_go_delta,allow_local_standard_sums_delta=allow_local_standard_sums_delta,allow_go_trinity_delta=allow_go_trinity_delta,allow_lexical_blocks_delta=allow_lexical_blocks_delta,allow_project_source_import_delta=allow_project_source_import_delta,allow_checked_array_get_delta=allow_checked_array_get_delta,allow_kotlin_import_delta=allow_kotlin_import_delta,allow_guarded_dynamic_range_delta=allow_guarded_dynamic_range_delta,allow_csharp_import_delta=allow_csharp_import_delta,allow_local_scalar_loans_delta=allow_local_scalar_loans_delta,allow_swift_import_delta=allow_swift_import_delta,allow_local_shared_reborrows_delta=allow_local_shared_reborrows_delta,allow_zig_import_delta=allow_zig_import_delta,allow_scoped_scalar_loans_delta=allow_scoped_scalar_loans_delta,allow_cpp_import_delta=allow_cpp_import_delta,allow_project_dependency_intent_delta=allow_project_dependency_intent_delta,allow_terminal_branch_loans_delta=allow_terminal_branch_loans_delta,allow_wat_import_delta=allow_wat_import_delta,allow_project_dependency_activation_delta=allow_project_dependency_activation_delta,allow_project_source_import_rust_delta=allow_project_source_import_rust_delta,allow_project_dependency_resolution_delta=allow_project_dependency_resolution_delta,allow_project_source_import_c_delta=allow_project_source_import_c_delta,allow_project_dependency_graph_resolution_delta=allow_project_dependency_graph_resolution_delta,allow_project_python_delta=allow_project_python_delta,allow_project_dependency_graph_lock_delta=allow_project_dependency_graph_lock_delta);assert call(exe,'capabilities')==call(dur,'capabilities')==expected
  src=root/'source.dur';src.write_text(SOURCE);wire=root/'source.durir';wire.write_bytes(call(exe,'ir',src));assert wire.read_bytes()==call(ref,'ir',src);counts['prior_ir_exact']+=1
  tasks=[('div',(9,0)),('add',(MAX,1)),('add',(20,22)),('pos',(dep(2),)),('add',(dep(1),dep(0))),('choose',(dep(3),dep(2),dep(4))),('div',(dep(4),1)),('both',(dep(3),True)),('choose',(dep(7),dep(2),0)),('add',(dep(8),0))]
  while len(tasks)<64:
   name=rng.choice(list(TYPES));ret,params=TYPES[name];args=[]
   for kind in params:
    eligible=[i for i,(n,_)in enumerate(tasks)if TYPES[n][0]==kind];literal=rng.choice((True,False)if kind=='b'else(MIN,MAX,-3,-1,0,1,3,7,42));args.append(dep(rng.choice(eligible))if eligible and rng.random()<.65 else literal)
   tasks.append((name,tuple(args)))
  names=['future_'+str(i)for i in range(len(tasks))];used={a[1]for _,args in tasks for a in args if isinstance(a,tuple)};term=[i for i in reversed(range(len(tasks)))if i not in used];assert term
  def expr(v):return 'await '+names[v[1]]if isinstance(v,tuple)else token(v)
  lines=['async flow {']+['  '+('int'if TYPES[n][0]=='i'else 'bool')+' '+names[i]+' = spawn '+n+'('+', '.join(map(expr,args))+'); // task '+str(i)for i,(n,args)in enumerate(tasks)]+['  await '+names[i]+';'for i in term]+['}']
  flow=root/'source.durflow';flow.write_text('\n'.join(lines)+'\n');canonical=('DURFLOW 1\n'+''.join('job '+n+''.join(' '+token(v)for v in args)+'\n'for n,args in tasks)).encode();jobs=root/'canonical';jobs.write_bytes(canonical)
  # Independent whitespace variation retains exact lowering; no ordinary DUR admission.
  alternate=root/'alternate.durflow';alternate.write_text('\n\n'+ '\n'.join(lines).replace(' = spawn ','\t=\nspawn ').replace(', ', ',\n')+'\n')
  before=snap(root)
  for b in (exe,dur):
   call(b,'ir',flow,reject=True);assert snap(root)==before;counts['ordinary_source_refused']+=1
   for f in (src,wire):
    for spec in (flow,alternate):assert call(b,'lower-flow',f,'--flow',spec)==canonical and snap(root)==before;counts['canonical_lowering_exact']+=1
  for cmd in ('lower-flow','async-flow'):
   args=[cmd,src,'--flow',flow,*(['--workers','2']if cmd=='async-flow'else [])]
   if reference_supports_async_source:assert call(ref,*args)==call(exe,*args);assert snap(root)==before;counts['prior_async_command_exact']+=1
   else:call(ref,*args,reject=True);assert snap(root)==before;counts['prior_new_command_refused']+=1
  for workers in (1,2,8):
   opts=['--workers',str(workers),'--fuel','100','--slot-budget','64'];old=json.loads(call(ref,'flow',wire,'--jobs',jobs,*opts));assert len(old['rows'])==64;all_reports=[]
   for b in (exe,dur):
    for f in (src,wire):
     raw=call(b,'async-flow',f,'--flow',flow,*opts);r=json.loads(raw);assert r['profile']=='genesis-typed-async-source-v1' and r['future_names']==names and r['terminal_awaits']==term and r['flow']==old;assert call(b,'async-flow',f,'--flow',flow,*opts)==raw and snap(root)==before;counts['nested_prior_flow_exact']+=64;counts['named_metadata_exact']+=1;all_reports.append(raw)
   assert all(x==all_reports[0]for x in all_reports);counts['all_cli_source_wire_exact']+=1
   if reference_supports_async_source:assert call(ref,'async-flow',wire,'--flow',flow,*opts)==all_reports[0];counts['prior_async_report_exact']+=1
  # Detached/unobserved, invalid reference/type/arity, duplicate terminal and noncanonical numbers.
  bad=['async flow {}','async flow { int x = spawn add(1,2); }','async flow { int x = spawn add(1,2); int x = spawn add(2,3); await x; }','async flow { int x = spawn add(await x,1); await x; }','async flow { int x = spawn add(await y,1); int y = spawn add(1,2); await x; }','async flow { bool x = spawn add(1,2); await x; }','async flow { int x = spawn add(true,1); await x; }','async flow { int x = spawn add(1); await x; }','async flow { int x = spawn unknown(1); await x; }','async flow { int x = spawn add(1,2); await x; await x; }','async flow { int x = spawn add(1,2); int y = spawn add(x,1); await y; }','async flow { int x = spawn add(01,2); await x; }','async flow { int x = spawn add(1+2,3); await x; }','async flow { int x = spawn add(1,2); detach x; }','async flow { int x = spawn add(1,2); await x; } garbage','async flow {'+''.join('int x'+str(i)+' = spawn add(1,2);'for i in range(65))+''.join('await x'+str(i)+';'for i in range(65))+'}']
  for text in bad:
   f=root/'bad.durflow';f.write_text(text);before=snap(root)
   for b in (exe,dur):
    for cmd in ('lower-flow','async-flow'):
     call(b,cmd,wire,'--flow',f,*(['--workers','2']if cmd=='async-flow'else []),reject=True);assert snap(root)==before;counts['invalid_no_write']+=1
  before=snap(root)
  for b in (exe,dur):
   for w,f,c in ((0,100,64),(9,100,64),(2,65537,64),(2,100,4097),(2,100,0)):
    call(b,'async-flow',src,'--flow',flow,'--workers',str(w),'--fuel',str(f),'--slot-budget',str(c),reject=True);assert snap(root)==before;counts['resource_no_write']+=1
 assert [digest(x)for x in(exe,dur,ref)]==pins
 return dict(candidate_sha256=pins[0],dur_sha256=pins[1],reference_sha256=pins[2],counts=dict(counts),proof=False,unexpected=0)
if __name__=='__main__':
 p=argparse.ArgumentParser()
 for n in ('dur','genesis','reference','report'):p.add_argument('--'+n,type=Path,required=True)
 p.add_argument('--allow-project-morph-verify-delta',action='store_true');p.add_argument('--reference-supports-async-source',action='store_true');p.add_argument('--allow-scalar-match-delta',action='store_true');p.add_argument('--allow-project-trinity-delta',action='store_true');p.add_argument('--allow-comptime-calls-delta',action='store_true');p.add_argument('--allow-project-go-delta',action='store_true');p.add_argument('--allow-local-standard-sums-delta',action='store_true');p.add_argument('--allow-go-trinity-delta',action='store_true');p.add_argument('--allow-lexical-blocks-delta',action='store_true');p.add_argument('--allow-project-source-import-delta',action='store_true');p.add_argument('--allow-checked-array-get-delta',action='store_true');p.add_argument('--allow-kotlin-import-delta',action='store_true');p.add_argument('--allow-guarded-dynamic-range-delta',action='store_true');p.add_argument('--allow-csharp-import-delta',action='store_true');p.add_argument('--allow-local-scalar-loans-delta',action='store_true');p.add_argument('--allow-swift-import-delta',action='store_true');p.add_argument('--allow-local-shared-reborrows-delta',action='store_true');p.add_argument('--allow-zig-import-delta',action='store_true');p.add_argument('--allow-scoped-scalar-loans-delta',action='store_true');p.add_argument('--allow-cpp-import-delta',action='store_true');p.add_argument('--allow-project-dependency-intent-delta',action='store_true');p.add_argument('--allow-terminal-branch-loans-delta',action='store_true');p.add_argument('--allow-wat-import-delta',action='store_true');p.add_argument('--allow-project-dependency-activation-delta',action='store_true');p.add_argument('--allow-project-source-import-rust-delta',action='store_true');p.add_argument('--allow-project-dependency-resolution-delta',action='store_true');p.add_argument('--allow-project-source-import-c-delta',action='store_true');p.add_argument('--allow-project-dependency-graph-resolution-delta',action='store_true');p.add_argument('--allow-project-python-delta',action='store_true');p.add_argument('--allow-project-dependency-graph-lock-delta',action='store_true');u=p.parse_args();u.report.write_text(json.dumps(qualify(u.genesis.resolve(),u.dur.resolve(),u.reference.resolve(),u.allow_project_morph_verify_delta,u.reference_supports_async_source,u.allow_scalar_match_delta,u.allow_project_trinity_delta,u.allow_comptime_calls_delta,u.allow_project_go_delta,u.allow_local_standard_sums_delta,u.allow_go_trinity_delta,u.allow_lexical_blocks_delta,u.allow_project_source_import_delta,u.allow_checked_array_get_delta,u.allow_kotlin_import_delta,u.allow_guarded_dynamic_range_delta,u.allow_csharp_import_delta,u.allow_local_scalar_loans_delta,u.allow_swift_import_delta,u.allow_local_shared_reborrows_delta,u.allow_zig_import_delta,u.allow_scoped_scalar_loans_delta,u.allow_cpp_import_delta,u.allow_project_dependency_intent_delta,u.allow_terminal_branch_loans_delta,u.allow_wat_import_delta,u.allow_project_dependency_activation_delta,u.allow_project_source_import_rust_delta,u.allow_project_dependency_resolution_delta,u.allow_project_source_import_c_delta,u.allow_project_dependency_graph_resolution_delta,u.allow_project_python_delta,u.allow_project_dependency_graph_lock_delta),indent=2)+'\n')
