#!/usr/bin/env python3
"""Independent bounded DAG schedule, cancellation and old scalar VM/parallel exact comparison."""
import argparse,collections,hashlib,json,random,tempfile,subprocess
from pathlib import Path
from acceptance46_registry import snap
from acceptance53_js_independent import exact_capability_append
MIN=-(1<<63);MAX=(1<<63)-1
SOURCE='''int add(int a,int b){return a+b;} int div(int a,int b){return a/b;} bool pos(int a){return a>0;} int choose(bool b,int a,int c){if(b){return a;}else{return c;}} bool both(bool a,bool b){return a&&b;} int main(){return 42;}'''
TYPES={'add':('i','ii'),'div':('i','ii'),'pos':('b','i'),'choose':('i','bii'),'both':('b','bb')}
def dep(i):return ('dep',i)
def token(x):return '@'+str(x[1])if isinstance(x,tuple)else str(x).lower()
def oracle(name,args):
 if name=='add':r=args[0]+args[1];return r if MIN<=r<=MAX else 'overflow'
 if name=='div':a,b=args;return 'division_by_zero'if b==0 else 'overflow'if a==MIN and b==-1 else (abs(a)//abs(b))*(1 if (a<0)==(b<0)else -1)
 if name=='pos':return args[0]>0
 if name=='choose':return args[1]if args[0]else args[2]
 if name=='both':return args[0]and args[1]
 raise AssertionError(name)
def digest(x):return hashlib.sha256(x.read_bytes()).hexdigest()
def qualify(exe,dur,ref,project_morph=False,reference_supports_flow=False,allow_async_source_delta=False,allow_project_morph_verify_delta=False,allow_scalar_match_delta=False,allow_project_trinity_delta=False,allow_comptime_calls_delta=False,allow_project_go_delta=False,allow_local_standard_sums_delta=False,allow_go_trinity_delta=False,allow_lexical_blocks_delta=False,allow_project_source_import_delta=False,allow_checked_array_get_delta=False,allow_kotlin_import_delta=False,allow_guarded_dynamic_range_delta=False,allow_csharp_import_delta=False,allow_local_scalar_loans_delta=False,allow_swift_import_delta=False,allow_local_shared_reborrows_delta=False,allow_zig_import_delta=False,allow_scoped_scalar_loans_delta=False,allow_cpp_import_delta=False,allow_project_dependency_intent_delta=False,allow_terminal_branch_loans_delta=False,allow_wat_import_delta=False,allow_project_dependency_activation_delta=False,allow_project_source_import_rust_delta=False,allow_project_dependency_resolution_delta=False,allow_project_source_import_c_delta=False,allow_project_dependency_graph_resolution_delta=False,allow_project_python_delta=False,allow_project_dependency_graph_lock_delta=False,allow_project_python_trinity_delta=False,allow_package_metadata_delta=False,allow_python_project_source_import_delta=False,allow_registry_metadata_delta=False,allow_project_javascript_delta=False,allow_project_typescript_delta=False,allow_typescript_project_source_import_delta=False,allow_multi_static_traits_delta=False,allow_javascript_project_source_import_delta=False,allow_static_trait_defaults_delta=False):
 counts=collections.Counter();rng=random.Random(65123);pins=[digest(x)for x in(exe,dur,ref)]
 with tempfile.TemporaryDirectory()as td:
  root=Path(td)
  def call(b,*args,reject=False):
   p=subprocess.run([b,'typed',*args],cwd=root,capture_output=True,timeout=60)
   if reject:assert p.returncode!=0 and not p.stdout and p.stderr,(args,p.returncode,p.stdout,p.stderr)
   else:assert p.returncode==0 and not p.stderr,(args,p.returncode,p.stdout,p.stderr)
   return p.stdout
  expected,_=exact_capability_append(call(ref,'capabilities'),None,allow_task_flow_delta=not reference_supports_flow,allow_project_morph_delta=project_morph,allow_async_source_delta=allow_async_source_delta,allow_project_morph_verify_delta=allow_project_morph_verify_delta,allow_scalar_match_delta=allow_scalar_match_delta,allow_project_trinity_delta=allow_project_trinity_delta,allow_comptime_calls_delta=allow_comptime_calls_delta,allow_project_go_delta=allow_project_go_delta,allow_local_standard_sums_delta=allow_local_standard_sums_delta,allow_go_trinity_delta=allow_go_trinity_delta,allow_lexical_blocks_delta=allow_lexical_blocks_delta,allow_project_source_import_delta=allow_project_source_import_delta,allow_checked_array_get_delta=allow_checked_array_get_delta,allow_kotlin_import_delta=allow_kotlin_import_delta,allow_guarded_dynamic_range_delta=allow_guarded_dynamic_range_delta,allow_csharp_import_delta=allow_csharp_import_delta,allow_local_scalar_loans_delta=allow_local_scalar_loans_delta,allow_swift_import_delta=allow_swift_import_delta,allow_local_shared_reborrows_delta=allow_local_shared_reborrows_delta,allow_zig_import_delta=allow_zig_import_delta,allow_scoped_scalar_loans_delta=allow_scoped_scalar_loans_delta,allow_cpp_import_delta=allow_cpp_import_delta,allow_project_dependency_intent_delta=allow_project_dependency_intent_delta,allow_terminal_branch_loans_delta=allow_terminal_branch_loans_delta,allow_wat_import_delta=allow_wat_import_delta,allow_project_dependency_activation_delta=allow_project_dependency_activation_delta,allow_project_source_import_rust_delta=allow_project_source_import_rust_delta,allow_project_dependency_resolution_delta=allow_project_dependency_resolution_delta,allow_project_source_import_c_delta=allow_project_source_import_c_delta,allow_project_dependency_graph_resolution_delta=allow_project_dependency_graph_resolution_delta,allow_project_python_delta=allow_project_python_delta,allow_project_dependency_graph_lock_delta=allow_project_dependency_graph_lock_delta,allow_project_python_trinity_delta=allow_project_python_trinity_delta,allow_package_metadata_delta=allow_package_metadata_delta,allow_python_project_source_import_delta=allow_python_project_source_import_delta,allow_registry_metadata_delta=allow_registry_metadata_delta,allow_project_javascript_delta=allow_project_javascript_delta,allow_project_typescript_delta=allow_project_typescript_delta,allow_typescript_project_source_import_delta=allow_typescript_project_source_import_delta,allow_multi_static_traits_delta=allow_multi_static_traits_delta,allow_javascript_project_source_import_delta=allow_javascript_project_source_import_delta,allow_static_trait_defaults_delta=allow_static_trait_defaults_delta);assert call(exe,'capabilities')==call(dur,'capabilities')==expected
  src=root/'source.dur';src.write_text(SOURCE);wire=root/'source.durir';wire.write_bytes(call(exe,'ir',src));assert wire.read_bytes()==call(ref,'ir',src)
  jobs=root/'jobs';parallel=root/'parallel';parallel.write_text('DURJOBS 1\njob add 1 2\njob div 9 0\njob pos 4\n')
  for b in (exe,dur):assert call(b,'parallel',wire,'--jobs',parallel,'--workers','2')==call(ref,'parallel',wire,'--jobs',parallel,'--workers','2');counts['old_parallel_exact']+=1
  # Reversed dependency order with two traps exercises minimum direct predecessor, not first arg or root failure.
  tasks=[('add',(MAX,1)),('div',(9,0)),('add',(40,2)),('pos',(dep(2),)),('add',(dep(1),dep(0))),('choose',(dep(3),dep(2),dep(4))),('div',(dep(4),1)),('both',(dep(3),True)),('choose',(dep(7),dep(2),0)),('add',(dep(8),0))]
  while len(tasks)<64:
   name=rng.choice(list(TYPES));ret,params=TYPES[name];args=[]
   for kind in params:
    eligible=[i for i,(n,_)in enumerate(tasks)if TYPES[n][0]==kind];literal=rng.choice((True,False)if kind=='b'else(MIN,MAX,-3,-1,0,1,3,7,42))
    args.append(dep(rng.choice(eligible))if eligible and rng.random()<.65 else literal)
   tasks.append((name,tuple(args)))
  jobs.write_text('DURFLOW 1\n'+''.join('job '+n+''.join(' '+token(v)for v in args)+'\n'for n,args in tasks));before=snap(root)
  values=[];waves=[];expect=[];ready=collections.Counter();slots=64;fuel=100
  for i,(name,aa)in enumerate(tasks):
   ds=[x[1]for x in aa if isinstance(x,tuple)];wave=max((waves[x]+1 for x in ds),default=0);waves.append(wave);blocked=[x for x in ds if type(values[x])is str or values[x] is None]
   if blocked:values.append(None);expect.append((wave,min(blocked),None));continue
   args=[values[x[1]]if isinstance(x,tuple)else x for x in aa];want=oracle(name,args);values.append(want);old=json.loads(call(ref,'run',wire,'--function',name,*sum((['--arg',token(v)]for v in args),[]),'--fuel',str(fuel),'--slot-budget',str(slots)))
   got=(old['trap']['kind']if old['outcome']=='trapped'else (old['value']['bool']if 'bool'in old['value']else int(old['value']['int'])));assert type(got)is type(want)and got==want,(name,args,got,want)
   expect.append((wave,None,old));ready[wave]+=1
  for workers in (1,2,8):
   args=['flow',wire,'--jobs',jobs,'--workers',str(workers),'--fuel',str(fuel),'--slot-budget',str(slots)]
   if reference_supports_flow:old_flow=call(ref,*args);assert snap(root)==before
   else:call(ref,*args,reject=True);assert snap(root)==before;counts['prior_flow_refused']+=1
   per=[min(workers,ready[w])for w in range(max(waves)+1)];first=None
   for b in (exe,dur):
    raw=call(b,*args);assert call(b,*args)==raw;counts['deterministic_exact']+=1
    if reference_supports_flow:assert raw==old_flow;counts['prior_flow_exact']+=1
    if first is None:first=raw
    else:assert first==raw;counts['both_cli_exact']+=1
    report=json.loads(raw);assert report['workers_per_wave']==per and report['concurrent_slot_limit']==max(per)*slots and report['total_fuel_limit']==len(tasks)*fuel and len(report['rows'])==len(tasks)
    used=collections.Counter()
    for i,row in enumerate(report['rows']):
     wave,blocked,old=expect[i];assert (row['index'],row['function'],row['wave'])==(i,tasks[i][0],wave)
     if blocked is not None:assert row==dict(index=i,wave=wave,function=tasks[i][0],status='cancelled',predecessor=blocked);counts['cancelled_exact']+=1
     else:
      assert row['status']=='executed' and row['worker']==used[wave]%per[wave];used[wave]+=1
      assert row['static_live_scalar_slots']==old['static_live_scalar_slots'] and row['peak_live_scalar_slots']==old['peak_live_scalar_slots'];expected_result={k:v for k,v in old.items()if k not in ('slot_budget','static_live_scalar_slots','peak_live_scalar_slots')};assert row['result']==expected_result;counts['actual_old_vm_exact']+=1
    assert snap(root)==before
  neg=['DURFLOW 1\n','DURFLOW 1\njob add @0 1\n','DURFLOW 1\njob add 1 2\njob pos @01\n','DURFLOW 1\njob pos 2\njob add @0 1\n','DURFLOW 1\njob div 1 0\njob unknown @0\n','DURFLOW 1\njob  add 1 2\n','DURFLOW 1\njob add 1 2','DURFLOW 1\n'+'job add 1 2\n'*65,'DURFLOW 1\njob add 01 2\n']
  for j in neg:
   bad=root/'bad';bad.write_text(j);before=snap(root)
   for b in (exe,dur):call(b,'flow',src,'--jobs',bad,'--workers','2',reject=True);assert snap(root)==before;counts['invalid_no_write']+=1
  before=snap(root)
  for b in (exe,dur):
   for w,f,c in ((0,100,64),(9,100,64),(2,65537,64),(2,100,4097),(2,100,0)):
    call(b,'flow',src,'--jobs',jobs,'--workers',str(w),'--fuel',str(f),'--slot-budget',str(c),reject=True);assert snap(root)==before;counts['resource_refusal_no_write']+=1
 assert [digest(x)for x in(exe,dur,ref)]==pins
 return dict(candidate_sha256=pins[0],dur_sha256=pins[1],reference_sha256=pins[2],counts=dict(counts),proof=False,unexpected=0)
if __name__=='__main__':
 p=argparse.ArgumentParser()
 for n in ('dur','genesis','reference','report'):p.add_argument('--'+n,type=Path,required=True)
 p.add_argument('--allow-project-morph-delta',action='store_true');p.add_argument('--reference-supports-flow',action='store_true');p.add_argument('--allow-async-source-delta',action='store_true');p.add_argument('--allow-project-morph-verify-delta',action='store_true');p.add_argument('--allow-scalar-match-delta',action='store_true');p.add_argument('--allow-project-trinity-delta',action='store_true');p.add_argument('--allow-comptime-calls-delta',action='store_true');p.add_argument('--allow-project-go-delta',action='store_true');p.add_argument('--allow-local-standard-sums-delta',action='store_true');p.add_argument('--allow-go-trinity-delta',action='store_true');p.add_argument('--allow-lexical-blocks-delta',action='store_true');p.add_argument('--allow-project-source-import-delta',action='store_true');p.add_argument('--allow-checked-array-get-delta',action='store_true');p.add_argument('--allow-kotlin-import-delta',action='store_true');p.add_argument('--allow-guarded-dynamic-range-delta',action='store_true');p.add_argument('--allow-csharp-import-delta',action='store_true');p.add_argument('--allow-local-scalar-loans-delta',action='store_true');p.add_argument('--allow-swift-import-delta',action='store_true');p.add_argument('--allow-local-shared-reborrows-delta',action='store_true');p.add_argument('--allow-zig-import-delta',action='store_true');p.add_argument('--allow-scoped-scalar-loans-delta',action='store_true');p.add_argument('--allow-cpp-import-delta',action='store_true');p.add_argument('--allow-project-dependency-intent-delta',action='store_true');p.add_argument('--allow-terminal-branch-loans-delta',action='store_true');p.add_argument('--allow-wat-import-delta',action='store_true');p.add_argument('--allow-project-dependency-activation-delta',action='store_true');p.add_argument('--allow-project-source-import-rust-delta',action='store_true');p.add_argument('--allow-project-dependency-resolution-delta',action='store_true');p.add_argument('--allow-project-source-import-c-delta',action='store_true');p.add_argument('--allow-project-dependency-graph-resolution-delta',action='store_true');p.add_argument('--allow-project-python-delta',action='store_true');p.add_argument('--allow-project-dependency-graph-lock-delta',action='store_true');p.add_argument("--allow-project-python-trinity-delta",action="store_true");p.add_argument("--allow-package-metadata-delta",action="store_true");p.add_argument("--allow-python-project-source-import-delta",action="store_true");p.add_argument("--allow-registry-metadata-delta",action="store_true");p.add_argument("--allow-project-javascript-delta",action="store_true");p.add_argument("--allow-project-typescript-delta",action="store_true");p.add_argument("--allow-typescript-project-source-import-delta",action="store_true");p.add_argument("--allow-multi-static-traits-delta",action="store_true");p.add_argument("--allow-javascript-project-source-import-delta",action="store_true");p.add_argument("--allow-static-trait-defaults-delta",action="store_true");u=p.parse_args();u.report.write_text(json.dumps(qualify(u.genesis.resolve(),u.dur.resolve(),u.reference.resolve(),u.allow_project_morph_delta,u.reference_supports_flow,u.allow_async_source_delta,u.allow_project_morph_verify_delta,u.allow_scalar_match_delta,u.allow_project_trinity_delta,u.allow_comptime_calls_delta,u.allow_project_go_delta,u.allow_local_standard_sums_delta,u.allow_go_trinity_delta,u.allow_lexical_blocks_delta,u.allow_project_source_import_delta,u.allow_checked_array_get_delta,u.allow_kotlin_import_delta,u.allow_guarded_dynamic_range_delta,u.allow_csharp_import_delta,u.allow_local_scalar_loans_delta,u.allow_swift_import_delta,u.allow_local_shared_reborrows_delta,u.allow_zig_import_delta,u.allow_scoped_scalar_loans_delta,u.allow_cpp_import_delta,u.allow_project_dependency_intent_delta,u.allow_terminal_branch_loans_delta,u.allow_wat_import_delta,u.allow_project_dependency_activation_delta,u.allow_project_source_import_rust_delta,u.allow_project_dependency_resolution_delta,u.allow_project_source_import_c_delta,u.allow_project_dependency_graph_resolution_delta,u.allow_project_python_delta,u.allow_project_dependency_graph_lock_delta,allow_project_python_trinity_delta=u.allow_project_python_trinity_delta,allow_package_metadata_delta=u.allow_package_metadata_delta,allow_python_project_source_import_delta=u.allow_python_project_source_import_delta,allow_registry_metadata_delta=u.allow_registry_metadata_delta,allow_project_javascript_delta=u.allow_project_javascript_delta,allow_project_typescript_delta=u.allow_project_typescript_delta,allow_typescript_project_source_import_delta=u.allow_typescript_project_source_import_delta,allow_multi_static_traits_delta=u.allow_multi_static_traits_delta,allow_javascript_project_source_import_delta=u.allow_javascript_project_source_import_delta,allow_static_trait_defaults_delta=u.allow_static_trait_defaults_delta),indent=2)+'\n')
