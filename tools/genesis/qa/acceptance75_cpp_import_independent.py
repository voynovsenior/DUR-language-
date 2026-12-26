#!/usr/bin/env python3
"""Independent constrained C++17 source import, actual O0/O2 UBSan finite verification."""
import argparse,collections,hashlib,itertools,json,random,subprocess,tempfile
from pathlib import Path
import acceptance32 as a
from acceptance46_registry import snap
from acceptance53_js_independent import exact_capability_append
MIN=-(1<<63);MAX=(1<<63)-1
SOURCE="""#include <cstdint>
namespace dur_source {
 std::int64_t f(std::int64_t a,std::int64_t b){std::int64_t x=a ^ std::int64_t{19};if(b < std::int64_t{0}){x &= b;}else{x |= b;}return x ^ std::int64_t{7};}
 std::int64_t precedence(std::int64_t a,std::int64_t b){return a | b & std::int64_t{7} ^ std::int64_t{3};}
 bool compare(std::int64_t a,std::int64_t b){return (a ^ b)>std::int64_t{0} || a==b;}
 std::int64_t consts(){const std::int64_t x=-std::int64_t{9223372036854775807}-std::int64_t{1};return x;}
 std::int64_t divs(){const std::int64_t q=-std::int64_t{7}/std::int64_t{3};const std::int64_t r=-std::int64_t{7}%std::int64_t{3};return q ^ r;}
 std::int64_t main(){return f(std::int64_t{42},std::int64_t{0});}
}
"""
def oracle(n,aa,mut):
 if n=='f':
  a,b=aa;x=a^(23 if mut else 19);return (x&b if b<0 else x|b)^7
 if n=='precedence':a,b=aa;return a|((b&7)^3)
 if n=='compare':a,b=aa;return (a^b)>0 or a==b
 if n=='consts':return MIN
 if n=='divs':return 1
 if n=='main':return (42^(23 if mut else 19))^7
 raise AssertionError(n)
def digest(f):
 with f.open('rb')as raw:return hashlib.file_digest(raw,'sha256').hexdigest()
def qualify(exe,dur,ref,cxx,allow_scoped_scalar_loans_delta=False,reference_supports_cpp_import=False,allow_project_dependency_intent_delta=False,allow_terminal_branch_loans_delta=False,allow_wat_import_delta=False,allow_project_dependency_activation_delta=False,allow_project_source_import_rust_delta=False,allow_project_dependency_resolution_delta=False,allow_project_source_import_c_delta=False,allow_project_dependency_graph_resolution_delta=False,allow_project_python_delta=False,allow_project_dependency_graph_lock_delta=False,allow_project_python_trinity_delta=False,allow_package_metadata_delta=False,allow_python_project_source_import_delta=False,allow_registry_metadata_delta=False,allow_project_javascript_delta=False,allow_project_typescript_delta=False,allow_typescript_project_source_import_delta=False,allow_multi_static_traits_delta=False,allow_javascript_project_source_import_delta=False,allow_static_trait_defaults_delta=False,allow_generic_static_trait_delta=False,allow_project_cpp_delta=False,allow_project_cpp_trinity_delta=False,allow_generic_receiver_chains_delta=False,allow_cpp_project_source_import_delta=False,allow_nonterminal_branch_loans_delta=False,allow_project_kotlin_delta=False,allow_shadowed_scalar_loans_delta=False):
 pins=[digest(f)for f in(exe,dur,ref,cxx)];version=subprocess.check_output([cxx,'--version']).decode().splitlines()[0];counts=collections.Counter();rng=random.Random(75117);edges=[MIN,MIN+1,-9007199254740993,-64,-1,0,1,7,63,64,9007199254740993,MAX]+[rng.randint(MIN,MAX)for _ in range(7)];rows=[(n,t)for n in ('f','precedence','compare')for t in itertools.product(edges,repeat=2)]+[('consts',()),('divs',()),('main',())]
 with tempfile.TemporaryDirectory()as td:
  root=Path(td);common=[cxx,'-std=c++17','-pedantic-errors','-fno-sanitize-recover=all','-fsanitize=undefined']
  def call(b,*args,reject=False):
   p=subprocess.run([b,'typed',*args],cwd=root,capture_output=True,timeout=60)
   if reject:assert p.returncode and not p.stdout and p.stderr,(args,p.returncode,p.stdout,p.stderr)
   else:assert not p.returncode and not p.stderr,(args,p.returncode,p.stdout,p.stderr)
   return p.stdout
  def compile_cpp(driver,out,opt='-O0',reject=False):
   p=subprocess.run([*common,opt,driver,'-o',out],capture_output=True,timeout=120,cwd=driver.parent)
   if reject:assert p.returncode and not out.exists();return p.stdout+p.stderr
   assert not p.returncode,(p.stdout,p.stderr)
  expected,_=exact_capability_append(call(ref,'capabilities'),None,allow_scoped_scalar_loans_delta=allow_scoped_scalar_loans_delta,allow_cpp_import_delta=not reference_supports_cpp_import,allow_project_dependency_intent_delta=allow_project_dependency_intent_delta,allow_terminal_branch_loans_delta=allow_terminal_branch_loans_delta,allow_wat_import_delta=allow_wat_import_delta,allow_project_dependency_activation_delta=allow_project_dependency_activation_delta,allow_project_source_import_rust_delta=allow_project_source_import_rust_delta,allow_project_dependency_resolution_delta=allow_project_dependency_resolution_delta,allow_project_source_import_c_delta=allow_project_source_import_c_delta,allow_project_dependency_graph_resolution_delta=allow_project_dependency_graph_resolution_delta,allow_project_python_delta=allow_project_python_delta,allow_project_dependency_graph_lock_delta=allow_project_dependency_graph_lock_delta,allow_project_python_trinity_delta=allow_project_python_trinity_delta,allow_package_metadata_delta=allow_package_metadata_delta,allow_python_project_source_import_delta=allow_python_project_source_import_delta,allow_registry_metadata_delta=allow_registry_metadata_delta,allow_project_javascript_delta=allow_project_javascript_delta,allow_project_typescript_delta=allow_project_typescript_delta,allow_typescript_project_source_import_delta=allow_typescript_project_source_import_delta,allow_multi_static_traits_delta=allow_multi_static_traits_delta,allow_javascript_project_source_import_delta=allow_javascript_project_source_import_delta,allow_static_trait_defaults_delta=allow_static_trait_defaults_delta,allow_generic_static_trait_delta=allow_generic_static_trait_delta,allow_project_cpp_delta=allow_project_cpp_delta,allow_project_cpp_trinity_delta=allow_project_cpp_trinity_delta,allow_generic_receiver_chains_delta=allow_generic_receiver_chains_delta,allow_cpp_project_source_import_delta=allow_cpp_project_source_import_delta,allow_nonterminal_branch_loans_delta=allow_nonterminal_branch_loans_delta,allow_project_kotlin_delta=allow_project_kotlin_delta,allow_shadowed_scalar_loans_delta=allow_shadowed_scalar_loans_delta);assert call(exe,'capabilities')==call(dur,'capabilities')==expected
  for mut in (False,True):
   wd=root/str(mut);wd.mkdir();f=wd/'Original.cpp';f.write_text(SOURCE.replace('a ^ std::int64_t{19}','a ^ std::int64_t{23}')if mut else SOURCE);before=snap(wd);out=wd/'imported.dur'
   if reference_supports_cpp_import:prior=call(ref,'import-source',f,'--from','cpp')
   else:call(ref,'import-source',f,'--from','cpp','--out',out,reject=True);counts['prior_refused']+=1
   assert snap(wd)==before
   source=call(exe,'import-source',f,'--from','cpp');assert call(dur,'import-source',f,'--from','c++')==call(exe,'import-source',f,'--from','c++')==source
   if reference_supports_cpp_import:assert source==prior;counts['prior_source_exact']+=1
   out.write_bytes(source);wire=wd/'source.durir';wire.write_bytes(call(exe,'ir',out));assert call(dur,'ir',out)==wire.read_bytes()==call(exe,'ir',wire)
   if reference_supports_cpp_import:assert call(ref,'ir',out)==wire.read_bytes();counts['prior_wire_exact']+=1
   recovered=wd/'recovered.dur';recovered.write_bytes(call(exe,'recover',wire));assert a.structural(call(exe,'ir',recovered))==a.structural(wire.read_bytes())
   want=[oracle(n,p,mut)for n,p in rows]
   def check(k,v):
    assert len(v)==len(want)and all(a.same(x,y)for x,y in zip(v,want)),(k,[(x,y)for x,y in zip(v,want)if not a.same(x,y)][:5]);counts[('mutant_'if mut else 'original_')+k]+=len(v)
    if mut:counts['expected_changes']+=sum(oracle(n,p,False)!=w for(n,p),w in zip(rows,want))
   for b,p in ((exe,out),(exe,wire),(exe,recovered),(dur,wire)):check('vm',[a.value(a.vm(b,p,a.Case(n,args,w)))for (n,args),w in zip(rows,want)])
   g=wd/'Generated.cpp';g.write_bytes(call(exe,'convert',wire,'--to','cpp'))
   for generated,path in ((False,f),(True,g)):
    nroot=wd/('generated'if generated else 'original');nroot.mkdir();(nroot/'module.cpp').write_bytes(path.read_bytes());driver=nroot/'driver.cpp';prefix='dur_genesis::dur_fn_'if generated else 'dur_source::'
    body='#define DUR_GENESIS_NO_MAIN\n#include "module.cpp"\n#include <iostream>\n#include <string>\n#include <type_traits>\ntemplate<class T> void report(T v){if constexpr (std::is_same_v<T,bool>)std::cout<<(v?"true":"false")<<"\\n";else{static_assert(std::is_same_v<T,std::int64_t>);std::cout<<v<<"\\n";}}\nint main(){std::string mode;while(std::cin>>mode){std::int64_t a,b;\n'
    for name in ('f','precedence','compare'):body+=f'if(mode=="{name}"){{std::cin>>a>>b;report({prefix}{name}(a,b));}}else '
    for name in ('consts','divs','main'):body+=f'if(mode=="{name}"){{report({prefix}{name}());}}else '
    body+='return 2;}return 0;}\n';driver.write_text(body);data=''.join(' '.join([n,*map(str,aa)])+'\n'for n,aa in rows)
    for opt in ('-O0','-O2'):
     binary=nroot/opt[1:];compile_cpp(driver,binary,opt);counts['native_compiles']+=1
     p=subprocess.run([binary],input=data,text=True,capture_output=True,timeout=60);assert not p.returncode and not p.stderr,(p.stdout[:200],p.stderr)
     check(('native_generated_cpp'if generated else 'native_original_cpp')+opt,[x=='true'if x in ('true','false')else int(x)for x in p.stdout.splitlines()])
   for args in (('import-source',g,'--from','cpp'),('import',g,'--from','cpp','--ir',wire)):
    before=snap(wd);call(exe,*args,'--out',wd/'absent.dur',reject=True);assert snap(wd)==before;counts['no_metadata_or_wrapper_import']+=1
  invalid=[
   'std::int64_t f(){return std::int64_t{1.5};}',
   'std::int64_t f(){return std::int64_t{42}}',
   'std::int64_t f(){return std::int64_t{9223372036854775808ULL};}']
  for i,s in enumerate(invalid):
   wd=root/f'Invalid{i}';wd.mkdir();f=wd/'module.cpp';f.write_text('#include <cstdint>\nnamespace dur_source { '+s+' }\n');driver=wd/'driver.cpp';driver.write_text('#include "module.cpp"\nint main(){return 0;}');msg=compile_cpp(driver,wd/'invalid',reject=True);assert b'error:'in msg,msg
   before=snap(wd)
   for b in (exe,dur):call(b,'import-source',f,'--from','cpp','--out',wd/'absent.dur',reject=True);assert snap(wd)==before;counts['actual_native_invalid_refused_no_write']+=1
  controls=[('std::int64_t f(std::int64_t x){return x+std::int64_t{1};}','std::numeric_limits<std::int64_t>::max()',None,'dynamic_ubsan_trap'),('std::int64_t f(bool x){return x+std::int64_t{1};}','true','2','native_coercion')]
  for i,(source,arg,want,label)in enumerate(controls):
   wd=root/f'Control{i}';wd.mkdir();f=wd/'module.cpp';f.write_text('#include <cstdint>\nnamespace dur_source { '+source+' }\n');drv=wd/'driver.cpp';drv.write_text('#include "module.cpp"\n#include <iostream>\n#include <limits>\nint main(){std::cout<<dur_source::f('+arg+')<<"\\n";}');binary=wd/'control';compile_cpp(drv,binary)
   p=subprocess.run([binary],text=True,capture_output=True,timeout=30)
   if want is None:assert p.returncode and not p.stdout and 'runtime error:' in p.stderr,p
   else:assert not p.returncode and not p.stderr and p.stdout.strip()==want,p
   before=snap(wd)
   for b in (exe,dur):call(b,'import-source',f,'--from','cpp','--out',wd/'absent.dur',reject=True);assert snap(wd)==before;counts['actual_'+label+'_refused_no_write']+=1
  bad=['std::int64_t f(std::int64_t x){return x<<std::int64_t{1};}','std::int64_t f(std::int64_t x){return x+1;}','std::int64_t f(std::int32_t x){return std::int64_t{42};}','std::int64_t f(std::int64_t x){auto y=x;return y;}','std::int64_t f(std::int64_t x){return x/std::int64_t{2};}','std::int64_t f(){return std::int64_t{9223372036854775807}+std::int64_t{1};}']
  for i,s in enumerate(bad):
   f=root/f'Bad{i}.cpp';f.write_text('#include <cstdint>\nnamespace dur_source { '+s+' }\n');before=snap(root)
   for b in (exe,dur):call(b,'import-source',f,'--from','cpp','--out',root/'absent.dur',reject=True);assert snap(root)==before;counts['unsupported_no_write']+=1
 assert [digest(f)for f in(exe,dur,ref,cxx)]==pins
 return dict(candidate_sha256=pins[0],dur_sha256=pins[1],reference_sha256=pins[2],cxx_sha256=pins[3],cxx_version=version,counts=dict(counts),proof=False,unexpected=0)
if __name__=='__main__':
 p=argparse.ArgumentParser()
 for n in ('dur','genesis','reference','cxx','report'):p.add_argument('--'+n,type=Path,required=True)
 p.add_argument('--allow-scoped-scalar-loans-delta',action='store_true');p.add_argument('--reference-supports-cpp-import',action='store_true');p.add_argument('--allow-project-dependency-intent-delta',action='store_true');p.add_argument('--allow-terminal-branch-loans-delta',action='store_true');p.add_argument('--allow-wat-import-delta',action='store_true');p.add_argument('--allow-project-dependency-activation-delta',action='store_true');p.add_argument('--allow-project-source-import-rust-delta',action='store_true');p.add_argument('--allow-project-dependency-resolution-delta',action='store_true');p.add_argument('--allow-project-source-import-c-delta',action='store_true');p.add_argument('--allow-project-dependency-graph-resolution-delta',action='store_true');p.add_argument('--allow-project-python-delta',action='store_true');p.add_argument('--allow-project-dependency-graph-lock-delta',action='store_true');p.add_argument("--allow-project-python-trinity-delta",action="store_true");p.add_argument("--allow-package-metadata-delta",action="store_true");p.add_argument("--allow-python-project-source-import-delta",action="store_true");p.add_argument("--allow-registry-metadata-delta",action="store_true");p.add_argument("--allow-project-javascript-delta",action="store_true");p.add_argument("--allow-project-typescript-delta",action="store_true");p.add_argument("--allow-typescript-project-source-import-delta",action="store_true");p.add_argument("--allow-multi-static-traits-delta",action="store_true");p.add_argument("--allow-javascript-project-source-import-delta",action="store_true");p.add_argument("--allow-static-trait-defaults-delta",action="store_true");p.add_argument("--allow-generic-static-trait-delta",action="store_true");p.add_argument("--allow-project-cpp-delta",action="store_true");p.add_argument("--allow-project-cpp-trinity-delta",action="store_true");p.add_argument("--allow-generic-receiver-chains-delta",action="store_true");p.add_argument("--allow-cpp-project-source-import-delta",action="store_true");p.add_argument("--allow-nonterminal-branch-loans-delta",action="store_true");p.add_argument("--allow-project-kotlin-delta",action="store_true");p.add_argument("--allow-shadowed-scalar-loans-delta",action="store_true");u=p.parse_args();u.report.write_text(json.dumps(qualify(u.genesis.resolve(),u.dur.resolve(),u.reference.resolve(),u.cxx.resolve(),u.allow_scoped_scalar_loans_delta,u.reference_supports_cpp_import,u.allow_project_dependency_intent_delta,u.allow_terminal_branch_loans_delta,u.allow_wat_import_delta,u.allow_project_dependency_activation_delta,u.allow_project_source_import_rust_delta,u.allow_project_dependency_resolution_delta,u.allow_project_source_import_c_delta,u.allow_project_dependency_graph_resolution_delta,u.allow_project_python_delta,u.allow_project_dependency_graph_lock_delta,allow_project_python_trinity_delta=u.allow_project_python_trinity_delta,allow_package_metadata_delta=u.allow_package_metadata_delta,allow_python_project_source_import_delta=u.allow_python_project_source_import_delta,allow_registry_metadata_delta=u.allow_registry_metadata_delta,allow_project_javascript_delta=u.allow_project_javascript_delta,allow_project_typescript_delta=u.allow_project_typescript_delta,allow_typescript_project_source_import_delta=u.allow_typescript_project_source_import_delta,allow_multi_static_traits_delta=u.allow_multi_static_traits_delta,allow_javascript_project_source_import_delta=u.allow_javascript_project_source_import_delta,allow_static_trait_defaults_delta=u.allow_static_trait_defaults_delta,allow_generic_static_trait_delta=u.allow_generic_static_trait_delta,allow_project_cpp_delta=u.allow_project_cpp_delta,allow_project_cpp_trinity_delta=u.allow_project_cpp_trinity_delta,allow_generic_receiver_chains_delta=u.allow_generic_receiver_chains_delta,allow_cpp_project_source_import_delta=u.allow_cpp_project_source_import_delta,allow_nonterminal_branch_loans_delta=u.allow_nonterminal_branch_loans_delta,allow_project_kotlin_delta=u.allow_project_kotlin_delta,allow_shadowed_scalar_loans_delta=u.allow_shadowed_scalar_loans_delta),indent=2)+'\n')
