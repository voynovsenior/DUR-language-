#!/usr/bin/env python3
"""Independent bounded local scalar loans, conflicts and checked native execution."""
import argparse,collections,hashlib,itertools,json,random,tempfile,subprocess,sys
from pathlib import Path
import acceptance32 as a
from acceptance46_registry import snap
from acceptance53_js_independent import exact_capability_append
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import trinity_ir8 as tr
MIN=-(1<<63);MAX=(1<<63)-1
SOURCE="""int exclusive(int n){mut int x=n;mut ref int p=mut ref x;*p=*p+22;return x;}
int shared(int n){ref int p=ref n;ref int q=ref n;return *p^*q^n;}
int sharedend(int n){mut int x=n;ref int p=ref x;int saved=*p;x+=1;return saved^x;}
int sequential(int n){mut int x=n;mut ref int p=mut ref x;*p=*p^7;mut ref int q=mut ref x;*q=*q^11;return x;}
bool toggle(bool b){mut bool x=b;mut ref bool p=mut ref x;*p=!*p;return x;}
int distinct(int n,int m){mut int x=n;mut int y=m;mut ref int p=mut ref x;mut ref int q=mut ref y;*p=*p^*q;*q=*q^3;return x^y;}
int main(){return exclusive(20);}
"""
def oracle(name,args,mut):
 if name=='exclusive' or name=='main':
  n=args[0]if args else 20;x=n+(23 if mut else 22);return x if MIN<=x<=MAX else 'overflow'
 if name=='shared':return args[0]
 if name=='sharedend':n=args[0];return 'overflow'if n==MAX else n^(n+1)
 if name=='sequential':return args[0]^7^11
 if name=='toggle':return not args[0]
 if name=='distinct':return args[0]^3
 raise AssertionError(name)
def digest(f):return hashlib.sha256(f.read_bytes()).hexdigest()
def qualify(exe,dur,ref,cc,rustc,go,skip_native=False,reference_supports_local_scalar_loans=False,allow_swift_import_delta=False,allow_local_shared_reborrows_delta=False,allow_zig_import_delta=False,allow_scoped_scalar_loans_delta=False,allow_cpp_import_delta=False,allow_project_dependency_intent_delta=False,allow_terminal_branch_loans_delta=False,allow_wat_import_delta=False,allow_project_dependency_activation_delta=False,allow_project_source_import_rust_delta=False,allow_project_dependency_resolution_delta=False,allow_project_source_import_c_delta=False,allow_project_dependency_graph_resolution_delta=False,allow_project_python_delta=False,allow_project_dependency_graph_lock_delta=False,allow_project_python_trinity_delta=False,allow_package_metadata_delta=False,allow_python_project_source_import_delta=False,allow_registry_metadata_delta=False,allow_project_javascript_delta=False,allow_project_typescript_delta=False,allow_typescript_project_source_import_delta=False,allow_multi_static_traits_delta=False,allow_javascript_project_source_import_delta=False,allow_static_trait_defaults_delta=False,allow_generic_static_trait_delta=False,allow_project_cpp_delta=False,allow_project_cpp_trinity_delta=False,allow_generic_receiver_chains_delta=False):
 counts=collections.Counter();rng=random.Random(70181);pins=[digest(x)for x in(exe,dur,ref)];tr.BOOL_FNS={'toggle'};edges=[MIN,MIN+1,-9007199254740993,-64,-3,-2,-1,0,1,2,3,7,63,64,9007199254740993,MAX-1,MAX]+[rng.randint(MIN,MAX)for _ in range(32)];rows=[(n,(x,))for n in ('exclusive','shared','sharedend','sequential')for x in edges]+[('distinct',(x,y))for x in edges for y in (MIN,-3,41,MAX)]+[('toggle',(b,))for b in (True,False)]+[('main',())]
 with tempfile.TemporaryDirectory()as td:
  root=Path(td)
  def call(b,*args,reject=False):
   p=subprocess.run([b,'typed',*args],cwd=root,capture_output=True,timeout=60)
   if reject:assert p.returncode!=0 and not p.stdout and p.stderr,(args,p.returncode,p.stdout,p.stderr)
   else:assert p.returncode==0 and not p.stderr,(args,p.returncode,p.stdout,p.stderr)
   return p.stderr if reject else p.stdout
  expected,_=exact_capability_append(call(ref,'capabilities'),None,allow_local_scalar_loans_delta=not reference_supports_local_scalar_loans,allow_swift_import_delta=allow_swift_import_delta,allow_local_shared_reborrows_delta=allow_local_shared_reborrows_delta,allow_zig_import_delta=allow_zig_import_delta,allow_scoped_scalar_loans_delta=allow_scoped_scalar_loans_delta,allow_cpp_import_delta=allow_cpp_import_delta,allow_project_dependency_intent_delta=allow_project_dependency_intent_delta,allow_terminal_branch_loans_delta=allow_terminal_branch_loans_delta,allow_wat_import_delta=allow_wat_import_delta,allow_project_dependency_activation_delta=allow_project_dependency_activation_delta,allow_project_source_import_rust_delta=allow_project_source_import_rust_delta,allow_project_dependency_resolution_delta=allow_project_dependency_resolution_delta,allow_project_source_import_c_delta=allow_project_source_import_c_delta,allow_project_dependency_graph_resolution_delta=allow_project_dependency_graph_resolution_delta,allow_project_python_delta=allow_project_python_delta,allow_project_dependency_graph_lock_delta=allow_project_dependency_graph_lock_delta,allow_project_python_trinity_delta=allow_project_python_trinity_delta,allow_package_metadata_delta=allow_package_metadata_delta,allow_python_project_source_import_delta=allow_python_project_source_import_delta,allow_registry_metadata_delta=allow_registry_metadata_delta,allow_project_javascript_delta=allow_project_javascript_delta,allow_project_typescript_delta=allow_project_typescript_delta,allow_typescript_project_source_import_delta=allow_typescript_project_source_import_delta,allow_multi_static_traits_delta=allow_multi_static_traits_delta,allow_javascript_project_source_import_delta=allow_javascript_project_source_import_delta,allow_static_trait_defaults_delta=allow_static_trait_defaults_delta,allow_generic_static_trait_delta=allow_generic_static_trait_delta,allow_project_cpp_delta=allow_project_cpp_delta,allow_project_cpp_trinity_delta=allow_project_cpp_trinity_delta,allow_generic_receiver_chains_delta=allow_generic_receiver_chains_delta)
  assert call(exe,'capabilities')==call(dur,'capabilities')==expected
  old=root/'old.dur';old.write_text('int main(){mut int x=40;x+=2;return x;}')
  for args in (('ir',old),('run',old),*(('convert',old,'--to',x)for x in json.loads(call(ref,'capabilities'))['export'])):assert call(exe,*args)==call(ref,*args);counts['prior_scalar_exact']+=1
  for mut in (False,True):
   wd=root/str(mut);wd.mkdir();source=wd/'source.dur';source.write_text(SOURCE.replace('*p+22','*p+23')if mut else SOURCE);before=snap(wd);no=wd/'absent.durir';
   if reference_supports_local_scalar_loans:prior_wire=call(ref,'ir',source);assert snap(wd)==before
   else:call(ref,'ir',source,'--out',no,reject=True);assert snap(wd)==before;counts['prior_loans_refused']+=1
   wire=wd/'source.durir';wire.write_bytes(call(exe,'ir',source))
   if reference_supports_local_scalar_loans:assert wire.read_bytes()==prior_wire;counts['prior_loans_wire_exact']+=1
   assert call(dur,'ir',source)==wire.read_bytes()and call(exe,'ir',wire)==wire.read_bytes();recovered=wd/'recover.dur';recovered.write_bytes(call(exe,'recover',wire));assert a.structural(call(exe,'ir',recovered))==a.structural(wire.read_bytes())
   wants=[oracle(n,p,mut)for n,p in rows];changed=sum(oracle(n,p,False)!=w for(n,p),w in zip(rows,wants));assert bool(changed)==mut
   def check(label,obs,coarse=False):
    exp=['arithmetic_trap'if type(v)is str else v for v in wants]if coarse else wants;assert len(obs)==len(exp)and all(a.same(x,y)for x,y in zip(obs,exp)),(label,[(x,y)for x,y in zip(obs,exp)if not a.same(x,y)][:6]);counts[('mutant_'if mut else 'original_')+label]+=len(exp)
    if mut:counts['expected_changes']+=changed
   for b,f in ((exe,source),(exe,wire),(exe,recovered),(dur,wire)):check('vm',[a.value(a.vm(b,f,a.Case(n,p,w)))for (n,p),w in zip(rows,wants)])
   if not skip_native:
    cases=[tr.Case(n,p,w)for(n,p),w in zip(rows,wants)]
    for target in ('c','rust','go','python'):check('native_'+target,tr.native_results(exe,wire,cases,target,cc,rustc,go),True)
  bad=['int main(){mut int x=1;mut ref int p=mut ref x;mut ref int q=mut ref x;return *p+*q;}','int main(){mut int x=1;mut ref int p=mut ref x;x=2;return *p;}','int main(){mut int x=1;ref int p=ref x;*p=2;return x;}','int main(){int x=1;mut ref int p=mut ref x;*p=2;return x;}','int main(){mut int x=1;ref int p=ref x;mut ref int q=mut ref x;return *p+*q;}','int main(){mut int x=1;mut ref int p=mut ref x;ref int q=ref *p;return *q;}','int main(){mut int x=1;mut ref int p=mut ref x;return p;}','int f(ref int x){return *x;}int main(){int y=1;return f(ref y);}']
  for i,s in enumerate(bad):
   f=root/f'bad{i}.dur';f.write_text(s);before=snap(root)
   for b in (exe,dur):
    err=call(b,'ir',f,'--out',root/'no.durir',reject=True);assert snap(root)==before;counts['unsupported_no_write']+=1
    if i in (0,1,4):assert b'DUR-O002' in err,err;counts['original_ownership_conflict_diagnostic']+=1
 assert [digest(x)for x in(exe,dur,ref)]==pins
 return dict(candidate_sha256=pins[0],dur_sha256=pins[1],reference_sha256=pins[2],counts=dict(counts),proof=False,unexpected=0)
if __name__=='__main__':
 p=argparse.ArgumentParser()
 for n in ('dur','genesis','reference','rustc','go','report'):p.add_argument('--'+n,type=Path,required=True)
 p.add_argument('--cc',default='cc');p.add_argument('--skip-native',action='store_true');p.add_argument('--allow-swift-import-delta',action='store_true');p.add_argument('--allow-local-shared-reborrows-delta',action='store_true');p.add_argument('--allow-zig-import-delta',action='store_true');p.add_argument('--allow-scoped-scalar-loans-delta',action='store_true');p.add_argument('--allow-cpp-import-delta',action='store_true');p.add_argument('--allow-project-dependency-intent-delta',action='store_true');p.add_argument('--allow-terminal-branch-loans-delta',action='store_true');p.add_argument('--allow-wat-import-delta',action='store_true');p.add_argument('--allow-project-dependency-activation-delta',action='store_true');p.add_argument('--allow-project-source-import-rust-delta',action='store_true');p.add_argument('--allow-project-dependency-resolution-delta',action='store_true');p.add_argument('--reference-supports-local-scalar-loans',action='store_true');p.add_argument('--allow-project-source-import-c-delta',action='store_true');p.add_argument('--allow-project-dependency-graph-resolution-delta',action='store_true');p.add_argument('--allow-project-python-delta',action='store_true');p.add_argument('--allow-project-dependency-graph-lock-delta',action='store_true');p.add_argument("--allow-project-python-trinity-delta",action="store_true");p.add_argument("--allow-package-metadata-delta",action="store_true");p.add_argument("--allow-python-project-source-import-delta",action="store_true");p.add_argument("--allow-registry-metadata-delta",action="store_true");p.add_argument("--allow-project-javascript-delta",action="store_true");p.add_argument("--allow-project-typescript-delta",action="store_true");p.add_argument("--allow-typescript-project-source-import-delta",action="store_true");p.add_argument("--allow-multi-static-traits-delta",action="store_true");p.add_argument("--allow-javascript-project-source-import-delta",action="store_true");p.add_argument("--allow-static-trait-defaults-delta",action="store_true");p.add_argument("--allow-generic-static-trait-delta",action="store_true");p.add_argument("--allow-project-cpp-delta",action="store_true");p.add_argument("--allow-project-cpp-trinity-delta",action="store_true");p.add_argument("--allow-generic-receiver-chains-delta",action="store_true");u=p.parse_args();u.report.write_text(json.dumps(qualify(u.genesis.resolve(),u.dur.resolve(),u.reference.resolve(),u.cc,u.rustc.resolve(),u.go.resolve(),u.skip_native,u.reference_supports_local_scalar_loans,u.allow_swift_import_delta,u.allow_local_shared_reborrows_delta,u.allow_zig_import_delta,u.allow_scoped_scalar_loans_delta,u.allow_cpp_import_delta,u.allow_project_dependency_intent_delta,u.allow_terminal_branch_loans_delta,u.allow_wat_import_delta,u.allow_project_dependency_activation_delta,u.allow_project_source_import_rust_delta,u.allow_project_dependency_resolution_delta,u.allow_project_source_import_c_delta,u.allow_project_dependency_graph_resolution_delta,u.allow_project_python_delta,u.allow_project_dependency_graph_lock_delta,allow_project_python_trinity_delta=u.allow_project_python_trinity_delta,allow_package_metadata_delta=u.allow_package_metadata_delta,allow_python_project_source_import_delta=u.allow_python_project_source_import_delta,allow_registry_metadata_delta=u.allow_registry_metadata_delta,allow_project_javascript_delta=u.allow_project_javascript_delta,allow_project_typescript_delta=u.allow_project_typescript_delta,allow_typescript_project_source_import_delta=u.allow_typescript_project_source_import_delta,allow_multi_static_traits_delta=u.allow_multi_static_traits_delta,allow_javascript_project_source_import_delta=u.allow_javascript_project_source_import_delta,allow_static_trait_defaults_delta=u.allow_static_trait_defaults_delta,allow_generic_static_trait_delta=u.allow_generic_static_trait_delta,allow_project_cpp_delta=u.allow_project_cpp_delta,allow_project_cpp_trinity_delta=u.allow_project_cpp_trinity_delta,allow_generic_receiver_chains_delta=u.allow_generic_receiver_chains_delta),indent=2)+'\n')
