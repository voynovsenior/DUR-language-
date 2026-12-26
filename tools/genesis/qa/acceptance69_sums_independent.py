#!/usr/bin/env python3
"""Independent bounded local Option/Result scalarization; no ABI or propagation claim."""
import argparse,collections,hashlib,itertools,json,random,tempfile,subprocess,sys
from pathlib import Path
import acceptance32 as a
from acceptance46_registry import snap
from acceptance53_js_independent import exact_capability_append
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import trinity_ir8 as tr
MIN=-(1<<63);MAX=(1<<63)-1
SOURCE='''int option(bool take,int x){mut Option<int> item=Option<int>::None;if(take){item=Option<int>::Some(x+1);}else{item=Option<int>::None;}match(item){Option::Some(n)=>{return n;},Option::None=>{return 17;}}}
bool result(bool take,int x){mut Result<int,bool> r=Result<int,bool>::Err(false);if(take){r=Result<int,bool>::Ok(x);}else{r=Result<int,bool>::Err(x>0);}match(r){Result::Ok(n)=>{return n<0;},Result::Err(b)=>{return b;}}}
bool staticbool(){Option<bool> x=Option<bool>::Some(true);match(x){Option::Some(v)=>{return v;},Option::None=>{return false;}}}
int staticerr(){Result<bool,int> x=Result<bool,int>::Err(-7);match(x){Result::Ok(b)=>{return 1/0;},Result::Err(n)=>{return n;}}}
int eager(bool take,int x){mut Option<int> a=Option<int>::Some(1/x);if(take){a=Option<int>::Some(42);}else{a=Option<int>::None;}match(a){Option::Some(v)=>{return v;},Option::None=>{return 0;}}}
int main(){return option(true,41);}
'''
def oracle(name,args,mut):
 if name=='option':f,x=args;return ('overflow'if x==MAX else x+1)if f else (18 if mut else 17)
 if name=='result':f,x=args;return x<0 if f else x>0
 if name=='staticbool':return True
 if name=='staticerr':return -7
 if name=='eager':f,x=args;return 'division_by_zero'if x==0 else (42 if f else 0)
 if name=='main':return 42
 raise AssertionError(name)
def digest(f):return hashlib.sha256(f.read_bytes()).hexdigest()
def qualify(exe,dur,ref,cc,rustc,go,skip_native=False,allow_go_trinity_delta=False,reference_supports_local_sums=False,allow_lexical_blocks_delta=False,allow_project_source_import_delta=False,allow_checked_array_get_delta=False,allow_kotlin_import_delta=False,allow_guarded_dynamic_range_delta=False,allow_csharp_import_delta=False,allow_local_scalar_loans_delta=False,allow_swift_import_delta=False,allow_local_shared_reborrows_delta=False,allow_zig_import_delta=False,allow_scoped_scalar_loans_delta=False,allow_cpp_import_delta=False,allow_project_dependency_intent_delta=False,allow_terminal_branch_loans_delta=False,allow_wat_import_delta=False,allow_project_dependency_activation_delta=False,allow_project_source_import_rust_delta=False,allow_project_dependency_resolution_delta=False,allow_project_source_import_c_delta=False,allow_project_dependency_graph_resolution_delta=False,allow_project_python_delta=False,allow_project_dependency_graph_lock_delta=False,allow_project_python_trinity_delta=False,allow_package_metadata_delta=False,allow_python_project_source_import_delta=False,allow_registry_metadata_delta=False):
 counts=collections.Counter();rng=random.Random(69181);pins=[digest(x)for x in(exe,dur,ref)];tr.BOOL_FNS={'result','staticbool'}
 edges=[MIN,MIN+1,-9007199254740993,-64,-3,-2,-1,0,1,2,3,7,63,64,9007199254740993,MAX-1,MAX]+[rng.randint(MIN,MAX)for _ in range(32)];rows=[(n,(f,x))for n in ('option','result','eager')for f,x in itertools.product((False,True),edges)]+[('staticbool',()),('staticerr',()),('main',())]
 with tempfile.TemporaryDirectory()as td:
  root=Path(td)
  def call(b,*args,reject=False):
   p=subprocess.run([b,'typed',*args],cwd=root,capture_output=True,timeout=60)
   if reject:assert p.returncode!=0 and not p.stdout and p.stderr,(args,p.returncode,p.stdout,p.stderr)
   else:assert p.returncode==0 and not p.stderr,(args,p.returncode,p.stdout,p.stderr)
   return p.stdout
  expected,_=exact_capability_append(call(ref,'capabilities'),None,allow_local_standard_sums_delta=not reference_supports_local_sums,allow_go_trinity_delta=allow_go_trinity_delta,allow_lexical_blocks_delta=allow_lexical_blocks_delta,allow_project_source_import_delta=allow_project_source_import_delta,allow_checked_array_get_delta=allow_checked_array_get_delta,allow_kotlin_import_delta=allow_kotlin_import_delta,allow_guarded_dynamic_range_delta=allow_guarded_dynamic_range_delta,allow_csharp_import_delta=allow_csharp_import_delta,allow_local_scalar_loans_delta=allow_local_scalar_loans_delta,allow_swift_import_delta=allow_swift_import_delta,allow_local_shared_reborrows_delta=allow_local_shared_reborrows_delta,allow_zig_import_delta=allow_zig_import_delta,allow_scoped_scalar_loans_delta=allow_scoped_scalar_loans_delta,allow_cpp_import_delta=allow_cpp_import_delta,allow_project_dependency_intent_delta=allow_project_dependency_intent_delta,allow_terminal_branch_loans_delta=allow_terminal_branch_loans_delta,allow_wat_import_delta=allow_wat_import_delta,allow_project_dependency_activation_delta=allow_project_dependency_activation_delta,allow_project_source_import_rust_delta=allow_project_source_import_rust_delta,allow_project_dependency_resolution_delta=allow_project_dependency_resolution_delta,allow_project_source_import_c_delta=allow_project_source_import_c_delta,allow_project_dependency_graph_resolution_delta=allow_project_dependency_graph_resolution_delta,allow_project_python_delta=allow_project_python_delta,allow_project_dependency_graph_lock_delta=allow_project_dependency_graph_lock_delta,allow_project_python_trinity_delta=allow_project_python_trinity_delta,allow_package_metadata_delta=allow_package_metadata_delta,allow_python_project_source_import_delta=allow_python_project_source_import_delta,allow_registry_metadata_delta=allow_registry_metadata_delta);assert call(exe,'capabilities')==call(dur,'capabilities')==expected
  old=root/'old.dur';old.write_text('int main(){int x=42;return x;}')
  for args in (('ir',old),('run',old),*(('convert',old,'--to',x)for x in json.loads(call(ref,'capabilities'))['export'])):assert call(exe,*args)==call(ref,*args);counts['prior_scalar_exact']+=1
  for mut in (False,True):
   wd=root/str(mut);wd.mkdir();source=wd/'source.dur';source.write_text(SOURCE.replace('return 17;','return 18;')if mut else SOURCE);before=snap(wd);no=wd/'absent.durir';
   if reference_supports_local_sums:prior_wire=call(ref,'ir',source);assert snap(wd)==before
   else:call(ref,'ir',source,'--out',no,reject=True);assert snap(wd)==before;counts['prior_sum_refused']+=1
   wire=wd/'source.durir';wire.write_bytes(call(exe,'ir',source))
   if reference_supports_local_sums:assert wire.read_bytes()==prior_wire;counts['prior_sum_wire_exact']+=1
   assert call(dur,'ir',source)==wire.read_bytes()and call(exe,'ir',wire)==wire.read_bytes();recovered=wd/'recover.dur';recovered.write_bytes(call(exe,'recover',wire));assert a.structural(call(exe,'ir',recovered))==a.structural(wire.read_bytes())
   wants=[oracle(n,p,mut)for n,p in rows];changed=sum(oracle(n,p,False)!=w for(n,p),w in zip(rows,wants));assert bool(changed)==mut
   def check(label,obs,coarse=False):
    exp=['arithmetic_trap'if type(v)is str else v for v in wants]if coarse else wants;assert len(obs)==len(exp)and all(a.same(x,y)for x,y in zip(obs,exp)),(label,[(x,y)for x,y in zip(obs,exp)if not a.same(x,y)][:6]);counts[('mutant_'if mut else 'original_')+label]+=len(exp)
    if mut:counts['expected_changes']+=changed
   for b,f in ((exe,source),(exe,wire),(exe,recovered),(dur,wire)):check('vm',[a.value(a.vm(b,f,a.Case(n,p,w)))for (n,p),w in zip(rows,wants)])
   if not skip_native:
    cases=[tr.Case(n,p,w)for(n,p),w in zip(rows,wants)]
    for target in ('c','rust','go','python'):check('native_'+target,tr.native_results(exe,wire,cases,target,cc,rustc,go),True)
  bad=['int main(){Option<int> x=Option<bool>::Some(true);match(x){Option::Some(n)=>{return n;},_=>{return 0;}}}','int main(){Option<int> x=Option<int>::None;match(x){Option::Some(n)=>{return n;}}}','int main(){Result<int,bool> x=Result<int,bool>::Ok(42);match(x){Result::Ok(n)=>{return n;},Result::Err(b)=>{return b;}}}','Option<int> f(){return Option<int>::Some(42);}int main(){Option<int> x=f();match(x){Option::Some(n)=>{return n;},_=>{return 0;}}}','int main(){Option<Option<int>> x=Option<Option<int>>::None;match(x){_=>{return 42;}}}','int main(){mut Option<int> x=Option<int>::Some(1);match(x){_=>{return 42;}}}','int main(){Option<int> x=Option<int>::Some(1);Option<int> y=Option<int>::Some(2);match(x){Option::Some(n)=>{return n;},_=>{return 0;}}}','int main(){Option<int> x=Option<int>::Some(1);match(x){Option::Some(n)=>{int a=n;return a;},_=>{return 0;}}}','int main(){Option<int> x=Option<int>::Some(1);match(x){Option::Some(n)=>{return n;},Option::Some(n)=>{return n;},_=>{return 0;}}}']
  for i,s in enumerate(bad):
   f=root/f'bad{i}.dur';f.write_text(s);before=snap(root)
   for b in (exe,dur):call(b,'ir',f,'--out',root/'no.durir',reject=True);assert snap(root)==before;counts['unsupported_no_write']+=1
 assert [digest(x)for x in(exe,dur,ref)]==pins
 return dict(candidate_sha256=pins[0],dur_sha256=pins[1],reference_sha256=pins[2],counts=dict(counts),proof=False,unexpected=0)
if __name__=='__main__':
 p=argparse.ArgumentParser()
 for n in ('dur','genesis','reference','rustc','go','report'):p.add_argument('--'+n,type=Path,required=True)
 p.add_argument('--cc',default='cc');p.add_argument('--skip-native',action='store_true');p.add_argument('--allow-go-trinity-delta',action='store_true');p.add_argument('--reference-supports-local-sums',action='store_true');p.add_argument('--allow-lexical-blocks-delta',action='store_true');p.add_argument('--allow-project-source-import-delta',action='store_true');p.add_argument('--allow-checked-array-get-delta',action='store_true');p.add_argument('--allow-kotlin-import-delta',action='store_true');p.add_argument('--allow-guarded-dynamic-range-delta',action='store_true');p.add_argument('--allow-csharp-import-delta',action='store_true');p.add_argument('--allow-local-scalar-loans-delta',action='store_true');p.add_argument('--allow-swift-import-delta',action='store_true');p.add_argument('--allow-local-shared-reborrows-delta',action='store_true');p.add_argument('--allow-zig-import-delta',action='store_true');p.add_argument('--allow-scoped-scalar-loans-delta',action='store_true');p.add_argument('--allow-cpp-import-delta',action='store_true');p.add_argument('--allow-project-dependency-intent-delta',action='store_true');p.add_argument('--allow-terminal-branch-loans-delta',action='store_true');p.add_argument('--allow-wat-import-delta',action='store_true');p.add_argument('--allow-project-dependency-activation-delta',action='store_true');p.add_argument('--allow-project-source-import-rust-delta',action='store_true');p.add_argument('--allow-project-dependency-resolution-delta',action='store_true');p.add_argument('--allow-project-source-import-c-delta',action='store_true');p.add_argument('--allow-project-dependency-graph-resolution-delta',action='store_true');p.add_argument('--allow-project-python-delta',action='store_true');p.add_argument('--allow-project-dependency-graph-lock-delta',action='store_true');p.add_argument("--allow-project-python-trinity-delta",action="store_true");p.add_argument("--allow-package-metadata-delta",action="store_true");p.add_argument("--allow-python-project-source-import-delta",action="store_true");p.add_argument("--allow-registry-metadata-delta",action="store_true");u=p.parse_args();u.report.write_text(json.dumps(qualify(u.genesis.resolve(),u.dur.resolve(),u.reference.resolve(),u.cc,u.rustc.resolve(),u.go.resolve(),u.skip_native,u.allow_go_trinity_delta,u.reference_supports_local_sums,u.allow_lexical_blocks_delta,u.allow_project_source_import_delta,u.allow_checked_array_get_delta,u.allow_kotlin_import_delta,u.allow_guarded_dynamic_range_delta,u.allow_csharp_import_delta,u.allow_local_scalar_loans_delta,u.allow_swift_import_delta,u.allow_local_shared_reborrows_delta,u.allow_zig_import_delta,u.allow_scoped_scalar_loans_delta,u.allow_cpp_import_delta,u.allow_project_dependency_intent_delta,u.allow_terminal_branch_loans_delta,u.allow_wat_import_delta,u.allow_project_dependency_activation_delta,u.allow_project_source_import_rust_delta,u.allow_project_dependency_resolution_delta,u.allow_project_source_import_c_delta,u.allow_project_dependency_graph_resolution_delta,u.allow_project_python_delta,u.allow_project_dependency_graph_lock_delta,allow_project_python_trinity_delta=u.allow_project_python_trinity_delta,allow_package_metadata_delta=u.allow_package_metadata_delta,allow_python_project_source_import_delta=u.allow_python_project_source_import_delta,allow_registry_metadata_delta=u.allow_registry_metadata_delta),indent=2)+'\n')
