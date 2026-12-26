#!/usr/bin/env python3
"""Independent terminal signed literal pattern match qualification."""
import argparse,collections,hashlib,itertools,json,random,tempfile,subprocess,sys
from pathlib import Path
import acceptance32 as a
from acceptance46_registry import snap
from acceptance53_js_independent import exact_capability_append
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import trinity_ir8 as tr
MIN=-(1<<63);MAX=(1<<63)-1
SOURCE='''int identity(int n){return n;} int quotient(int a,int b){return a/b;}
int classify(int n){match(identity(n)){-9223372036854775808=>{return 11;},-1=>{return 1/0;},0=>{return 42;},1=>{return 9223372036854775807+1;},9223372036854775807=>{return -3;},_=>{return n^7;}}}
int dividematch(int a,int b){match(quotient(a,b)){-1=>{return -5;},0=>{return 2;},2=>{return a<<b;},_=>{return a;}}}
int spell(int n){match(n){0x1=>{return 7;},0x2=>{return 9;},_=>{return 8;}}}
bool bit(bool f){match(f){true=>{return false;},false=>{return true;}}}
int main(){return classify(0);}
'''
def oracle(name,args,mut):
 try:
  if name=='classify':
   x,=args
   if x==MIN:return 12 if mut else 11
   if x==-1:return 'division_by_zero'
   if x==0:return 42
   if x==1:return 'overflow'
   if x==MAX:return -3
   return x^7
  if name=='dividematch':
   x,y=args;q=tr.div(x,y)
   if q==-1:return -5
   if q==0:return 2
   if q==2:return tr.shl(x,y)
   return x
  if name=='spell':return {1:7,2:9}.get(args[0],8)
  if name=='bit':return not args[0]
  if name=='main':return 42
  raise AssertionError(name)
 except tr.ArithmeticTrap as e:return str(e)
def digest(f):return hashlib.sha256(f.read_bytes()).hexdigest()
def qualify(exe,dur,ref,cc,rustc,go,skip_native=False,allow_project_trinity_delta=False,reference_supports_scalar_match=False,allow_comptime_calls_delta=False,allow_project_go_delta=False,allow_local_standard_sums_delta=False,allow_go_trinity_delta=False,allow_lexical_blocks_delta=False,allow_project_source_import_delta=False,allow_checked_array_get_delta=False,allow_kotlin_import_delta=False,allow_guarded_dynamic_range_delta=False,allow_csharp_import_delta=False,allow_local_scalar_loans_delta=False,allow_swift_import_delta=False,allow_local_shared_reborrows_delta=False,allow_zig_import_delta=False,allow_scoped_scalar_loans_delta=False,allow_cpp_import_delta=False,allow_project_dependency_intent_delta=False,allow_terminal_branch_loans_delta=False,allow_wat_import_delta=False,allow_project_dependency_activation_delta=False,allow_project_source_import_rust_delta=False,allow_project_dependency_resolution_delta=False,allow_project_source_import_c_delta=False,allow_project_dependency_graph_resolution_delta=False,allow_project_python_delta=False,allow_project_dependency_graph_lock_delta=False,allow_project_python_trinity_delta=False,allow_package_metadata_delta=False,allow_python_project_source_import_delta=False,allow_registry_metadata_delta=False,allow_project_javascript_delta=False,allow_project_typescript_delta=False,allow_typescript_project_source_import_delta=False,allow_multi_static_traits_delta=False,allow_javascript_project_source_import_delta=False,allow_static_trait_defaults_delta=False,allow_generic_static_trait_delta=False,allow_project_cpp_delta=False,allow_project_cpp_trinity_delta=False,allow_generic_receiver_chains_delta=False):
 counts=collections.Counter();rng=random.Random(67114);pins=[digest(x)for x in(exe,dur,ref)];tr.BOOL_FNS={'bit'}
 edges=[MIN,MIN+1,-9007199254740993,-64,-3,-2,-1,0,1,2,3,7,63,64,9007199254740993,MAX-1,MAX];pairs=list(itertools.product(edges,(-3,-1,0,1,2,3,63,64)))+[(rng.randint(MIN,MAX),rng.choice(edges))for _ in range(32)];rows=[('classify',(x,))for x in edges+[rng.randint(MIN,MAX)for _ in range(32)]]+[('dividematch',v)for v in pairs]+[('spell',(x,))for x in edges]+[('bit',(True,)),('bit',(False,)),('main',())]
 with tempfile.TemporaryDirectory()as td:
  root=Path(td)
  def call(b,*args,reject=False,typed=True):
   p=subprocess.run([b,*(['typed']if typed else []),*args],cwd=root,capture_output=True,timeout=60)
   if reject:assert p.returncode!=0 and not p.stdout and p.stderr,(args,p.returncode,p.stdout,p.stderr)
   else:assert p.returncode==0 and not p.stderr,(args,p.returncode,p.stdout,p.stderr)
   return p.stdout
  expected,_=exact_capability_append(call(ref,'capabilities'),None,allow_scalar_match_delta=not reference_supports_scalar_match,allow_project_trinity_delta=allow_project_trinity_delta,allow_comptime_calls_delta=allow_comptime_calls_delta,allow_project_go_delta=allow_project_go_delta,allow_local_standard_sums_delta=allow_local_standard_sums_delta,allow_go_trinity_delta=allow_go_trinity_delta,allow_lexical_blocks_delta=allow_lexical_blocks_delta,allow_project_source_import_delta=allow_project_source_import_delta,allow_checked_array_get_delta=allow_checked_array_get_delta,allow_kotlin_import_delta=allow_kotlin_import_delta,allow_guarded_dynamic_range_delta=allow_guarded_dynamic_range_delta,allow_csharp_import_delta=allow_csharp_import_delta,allow_local_scalar_loans_delta=allow_local_scalar_loans_delta,allow_swift_import_delta=allow_swift_import_delta,allow_local_shared_reborrows_delta=allow_local_shared_reborrows_delta,allow_zig_import_delta=allow_zig_import_delta,allow_scoped_scalar_loans_delta=allow_scoped_scalar_loans_delta,allow_cpp_import_delta=allow_cpp_import_delta,allow_project_dependency_intent_delta=allow_project_dependency_intent_delta,allow_terminal_branch_loans_delta=allow_terminal_branch_loans_delta,allow_wat_import_delta=allow_wat_import_delta,allow_project_dependency_activation_delta=allow_project_dependency_activation_delta,allow_project_source_import_rust_delta=allow_project_source_import_rust_delta,allow_project_dependency_resolution_delta=allow_project_dependency_resolution_delta,allow_project_source_import_c_delta=allow_project_source_import_c_delta,allow_project_dependency_graph_resolution_delta=allow_project_dependency_graph_resolution_delta,allow_project_python_delta=allow_project_python_delta,allow_project_dependency_graph_lock_delta=allow_project_dependency_graph_lock_delta,allow_project_python_trinity_delta=allow_project_python_trinity_delta,allow_package_metadata_delta=allow_package_metadata_delta,allow_python_project_source_import_delta=allow_python_project_source_import_delta,allow_registry_metadata_delta=allow_registry_metadata_delta,allow_project_javascript_delta=allow_project_javascript_delta,allow_project_typescript_delta=allow_project_typescript_delta,allow_typescript_project_source_import_delta=allow_typescript_project_source_import_delta,allow_multi_static_traits_delta=allow_multi_static_traits_delta,allow_javascript_project_source_import_delta=allow_javascript_project_source_import_delta,allow_static_trait_defaults_delta=allow_static_trait_defaults_delta,allow_generic_static_trait_delta=allow_generic_static_trait_delta,allow_project_cpp_delta=allow_project_cpp_delta,allow_project_cpp_trinity_delta=allow_project_cpp_trinity_delta,allow_generic_receiver_chains_delta=allow_generic_receiver_chains_delta);assert call(exe,'capabilities')==call(dur,'capabilities')==expected
  # Old Bool syntax must remain exact and legacy integer match continues refusing.
  old=root/'bool.dur';old.write_text('bool f(bool x){match(x){true=>{return false;},_=>{return true;}}}int main(){if(f(false)){return 42;}else{return 0;}}')
  for args in (('ir',old),('run',old),*(('convert',old,'--to',x)for x in json.loads(call(ref,'capabilities'))['export'])):assert call(exe,*args)==call(ref,*args);counts['prior_bool_exact']+=1
  for mut in (False,True):
   wd=root/str(mut);wd.mkdir();source=wd/'source.dur';source.write_text(SOURCE.replace('return 11;','return 12;')if mut else SOURCE);before=snap(wd);no=wd/'absent.durir'
   if reference_supports_scalar_match:old_wire=call(ref,'ir',source);assert snap(wd)==before
   else:call(ref,'ir',source,'--out',no,reject=True);assert snap(wd)==before;counts['prior_integer_match_refused']+=1
   for b in (exe,dur):call(b,'ir',source,'--out',no,reject=True,typed=False);assert snap(wd)==before;counts['legacy_integer_match_refused']+=1
   wire=wd/'source.durir';wire.write_bytes(call(exe,'ir',source))
   if reference_supports_scalar_match:assert wire.read_bytes()==old_wire;counts['prior_integer_match_wire_exact']+=1
   assert call(dur,'ir',source)==wire.read_bytes() and call(exe,'ir',wire)==wire.read_bytes();recovered=wd/'recover.dur';recovered.write_bytes(call(exe,'recover',wire));assert a.structural(call(exe,'ir',recovered))==a.structural(wire.read_bytes())
   wants=[oracle(n,p,mut)for n,p in rows];changed=sum(oracle(n,p,False)!=w for(n,p),w in zip(rows,wants));assert bool(changed)==mut
   def check(label,obs,coarse=False):
    exp=['arithmetic_trap'if type(v)is str else v for v in wants]if coarse else wants;assert len(obs)==len(exp)and all(a.same(x,y)for x,y in zip(obs,exp)),(label,[(x,y)for x,y in zip(obs,exp)if not a.same(x,y)][:6]);counts[('mutant_'if mut else 'original_')+label]+=len(exp)
    if mut:counts['expected_changes']+=changed
   for b,f in ((exe,source),(exe,wire),(exe,recovered),(dur,wire)):
    reports=[a.vm(b,f,a.Case(n,p,w),trace=512)for(n,p),w in zip(rows,wants)];check('vm',[a.value(r)for r in reports]);
    for (n,p),r in zip(rows,reports):
     selector={'classify':'identity','dividematch':'quotient'}.get(n)
     if selector is None:continue
     assert not r['trace_truncated'];assert sum(e['function']==selector and e['pc']==0 and e['phase']=='before'for e in r['trace'])==1;counts['single_scrutinee_trace']+=1
   if not skip_native:
    cases=[tr.Case(n,p,w)for(n,p),w in zip(rows,wants)]
    for target in ('c','rust','go','python'):check('native_'+target,tr.native_results(exe,wire,cases,target,cc,rustc,go),True)
  bad=['int main(){match(1){1=>{return 1;}}}','int main(){match(1){1=>{return 1;},0x1=>{return 2;},_=>{return 3;}}}','int main(){match(1){0=>{return 1;},-0=>{return 2;},_=>{return 3;}}}','int main(){match(1){1=>{return 1;},_=>{return 3;},2=>{return 2;}}}','int main(){match(true){1=>{return 1;},_=>{return 3;}}}','int main(){match(1){1=>{return true;},_=>{return 3;}}}','int main(){match(1){1=>{int a=1;return a;},_=>{return 3;}}}','int main(){if(true){match(1){1=>{return 1;},_=>{return 3;}}}else{return 0;}}','int main(){match(1){_=>{return 3;}}}','int main(){match(1){9223372036854775808=>{return 1;},_=>{return 3;}}}','int main(){match(1){'+''.join(str(i)+'=>{return '+str(i)+';},'for i in range(9))+'_=>{return 3;}}}',''.join('int f'+str(i)+'(int x){match(x){1=>{return 1;},_=>{return 0;}}}'for i in range(9))+'int main(){return 0;}']
  for i,s in enumerate(bad):
   f=root/f'bad{i}.dur';f.write_text(s);before=snap(root)
   for b in (exe,dur):call(b,'ir',f,'--out',root/'no.durir',reject=True);assert snap(root)==before;counts['unsupported_no_write']+=1
 assert [digest(x)for x in(exe,dur,ref)]==pins
 return dict(candidate_sha256=pins[0],dur_sha256=pins[1],reference_sha256=pins[2],counts=dict(counts),proof=False,unexpected=0)
if __name__=='__main__':
 p=argparse.ArgumentParser()
 for n in ('dur','genesis','reference','rustc','go','report'):p.add_argument('--'+n,type=Path,required=True)
 p.add_argument('--cc',default='cc');p.add_argument('--skip-native',action='store_true');p.add_argument('--allow-project-trinity-delta',action='store_true');p.add_argument('--reference-supports-scalar-match',action='store_true');p.add_argument('--allow-comptime-calls-delta',action='store_true');p.add_argument('--allow-project-go-delta',action='store_true');p.add_argument('--allow-local-standard-sums-delta',action='store_true');p.add_argument('--allow-go-trinity-delta',action='store_true');p.add_argument('--allow-lexical-blocks-delta',action='store_true');p.add_argument('--allow-project-source-import-delta',action='store_true');p.add_argument('--allow-checked-array-get-delta',action='store_true');p.add_argument('--allow-kotlin-import-delta',action='store_true');p.add_argument('--allow-guarded-dynamic-range-delta',action='store_true');p.add_argument('--allow-csharp-import-delta',action='store_true');p.add_argument('--allow-local-scalar-loans-delta',action='store_true');p.add_argument('--allow-swift-import-delta',action='store_true');p.add_argument('--allow-local-shared-reborrows-delta',action='store_true');p.add_argument('--allow-zig-import-delta',action='store_true');p.add_argument('--allow-scoped-scalar-loans-delta',action='store_true');p.add_argument('--allow-cpp-import-delta',action='store_true');p.add_argument('--allow-project-dependency-intent-delta',action='store_true');p.add_argument('--allow-terminal-branch-loans-delta',action='store_true');p.add_argument('--allow-wat-import-delta',action='store_true');p.add_argument('--allow-project-dependency-activation-delta',action='store_true');p.add_argument('--allow-project-source-import-rust-delta',action='store_true');p.add_argument('--allow-project-dependency-resolution-delta',action='store_true');p.add_argument('--allow-project-source-import-c-delta',action='store_true');p.add_argument('--allow-project-dependency-graph-resolution-delta',action='store_true');p.add_argument('--allow-project-python-delta',action='store_true');p.add_argument('--allow-project-dependency-graph-lock-delta',action='store_true');p.add_argument("--allow-project-python-trinity-delta",action="store_true");p.add_argument("--allow-package-metadata-delta",action="store_true");p.add_argument("--allow-python-project-source-import-delta",action="store_true");p.add_argument("--allow-registry-metadata-delta",action="store_true");p.add_argument("--allow-project-javascript-delta",action="store_true");p.add_argument("--allow-project-typescript-delta",action="store_true");p.add_argument("--allow-typescript-project-source-import-delta",action="store_true");p.add_argument("--allow-multi-static-traits-delta",action="store_true");p.add_argument("--allow-javascript-project-source-import-delta",action="store_true");p.add_argument("--allow-static-trait-defaults-delta",action="store_true");p.add_argument("--allow-generic-static-trait-delta",action="store_true");p.add_argument("--allow-project-cpp-delta",action="store_true");p.add_argument("--allow-project-cpp-trinity-delta",action="store_true");p.add_argument("--allow-generic-receiver-chains-delta",action="store_true");u=p.parse_args();u.report.write_text(json.dumps(qualify(u.genesis.resolve(),u.dur.resolve(),u.reference.resolve(),u.cc,u.rustc.resolve(),u.go.resolve(),u.skip_native,u.allow_project_trinity_delta,u.reference_supports_scalar_match,u.allow_comptime_calls_delta,u.allow_project_go_delta,u.allow_local_standard_sums_delta,u.allow_go_trinity_delta,u.allow_lexical_blocks_delta,u.allow_project_source_import_delta,u.allow_checked_array_get_delta,u.allow_kotlin_import_delta,u.allow_guarded_dynamic_range_delta,u.allow_csharp_import_delta,u.allow_local_scalar_loans_delta,u.allow_swift_import_delta,u.allow_local_shared_reborrows_delta,u.allow_zig_import_delta,u.allow_scoped_scalar_loans_delta,u.allow_cpp_import_delta,u.allow_project_dependency_intent_delta,u.allow_terminal_branch_loans_delta,u.allow_wat_import_delta,u.allow_project_dependency_activation_delta,u.allow_project_source_import_rust_delta,u.allow_project_dependency_resolution_delta,u.allow_project_source_import_c_delta,u.allow_project_dependency_graph_resolution_delta,u.allow_project_python_delta,u.allow_project_dependency_graph_lock_delta,allow_project_python_trinity_delta=u.allow_project_python_trinity_delta,allow_package_metadata_delta=u.allow_package_metadata_delta,allow_python_project_source_import_delta=u.allow_python_project_source_import_delta,allow_registry_metadata_delta=u.allow_registry_metadata_delta,allow_project_javascript_delta=u.allow_project_javascript_delta,allow_project_typescript_delta=u.allow_project_typescript_delta,allow_typescript_project_source_import_delta=u.allow_typescript_project_source_import_delta,allow_multi_static_traits_delta=u.allow_multi_static_traits_delta,allow_javascript_project_source_import_delta=u.allow_javascript_project_source_import_delta,allow_static_trait_defaults_delta=u.allow_static_trait_defaults_delta,allow_generic_static_trait_delta=u.allow_generic_static_trait_delta,allow_project_cpp_delta=u.allow_project_cpp_delta,allow_project_cpp_trinity_delta=u.allow_project_cpp_trinity_delta,allow_generic_receiver_chains_delta=u.allow_generic_receiver_chains_delta),indent=2)+'\n')
