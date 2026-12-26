#!/usr/bin/env python3
"""Independent constrained Swift import, actual Swift native source/reexport, finite verification."""
import argparse,collections,hashlib,itertools,json,os,random,resource,subprocess,tempfile
from pathlib import Path
import acceptance32 as a
from acceptance46_registry import snap
from acceptance53_js_independent import exact_capability_append
MIN=-(1<<63);MAX=(1<<63)-1
SOURCE="""func f(_ a: Int64, _ b: Int64) -> Int64 {
 var x: Int64 = a ^ Int64(19);
 if (b < Int64(0)) { x = x & b; } else { x = x | b; }
 return x ^ Int64(7);
}
func precedence(_ a: Int64, _ b: Int64) -> Int64 { return a | b & Int64(7) ^ Int64(3); }
func test(_ a: Int64, _ b: Int64) -> Bool { return (a ^ b) > Int64(0) || a == b; }
func consts() -> Int64 { let x: Int64 = -Int64(9223372036854775807) - Int64(1); return x; }
func main() -> Int64 { return f(Int64(42), Int64(0)); }
"""
def oracle(n,aa,mut):
 if n=='f':
  a,b=aa;x=a^(23 if mut else 19);return (x&b if b<0 else x|b)^7
 if n=='precedence':a,b=aa;return (a|(b&7))^3
 if n=='test':a,b=aa;return (a^b)>0 or a==b
 if n=='consts':return MIN
 if n=='main':return (42^(23 if mut else 19))^7
 raise AssertionError(n)
def digest(f):
 with f.open('rb')as raw:return hashlib.file_digest(raw,'sha256').hexdigest()
def qualify(exe,dur,ref,swift,archive,allow_local_scalar_loans_delta=False,reference_supports_swift_import=False,allow_local_shared_reborrows_delta=False,allow_zig_import_delta=False,allow_scoped_scalar_loans_delta=False,allow_cpp_import_delta=False,allow_project_dependency_intent_delta=False,allow_terminal_branch_loans_delta=False,allow_wat_import_delta=False,allow_project_dependency_activation_delta=False,allow_project_source_import_rust_delta=False,allow_project_dependency_resolution_delta=False,allow_project_source_import_c_delta=False,allow_project_dependency_graph_resolution_delta=False,allow_project_python_delta=False,allow_project_dependency_graph_lock_delta=False,allow_project_python_trinity_delta=False,allow_package_metadata_delta=False,allow_python_project_source_import_delta=False,allow_registry_metadata_delta=False,allow_project_javascript_delta=False,allow_project_typescript_delta=False,allow_typescript_project_source_import_delta=False,allow_multi_static_traits_delta=False,allow_javascript_project_source_import_delta=False,allow_static_trait_defaults_delta=False,allow_generic_static_trait_delta=False,allow_project_cpp_delta=False,allow_project_cpp_trinity_delta=False,allow_generic_receiver_chains_delta=False,allow_cpp_project_source_import_delta=False,allow_nonterminal_branch_loans_delta=False,allow_project_kotlin_delta=False,allow_shadowed_scalar_loans_delta=False):
 toolpins={archive:'d47b7416f68e75b3b8ed538c939dc6e5a9e9a8de2d605389661d2ef31e75b772',swift:'9f3f9b90c97f25a4038d4988ba886a794ee735f556cad10b94cbf8d39d4b6ba5',swift.parent/'swift-frontend':'5028a44502bcc4d9e0085797fc502322c446bf4108936266a5503fe25e0fbfbc',swift.parent.parent/'lib/swift/linux/libswiftCore.so':'a01acc1b67ce1474487279ca72da8e814929d6f19dc6446020e5a558deb46329',swift.parent/'clang':'93c1194cde7368acc5486a9627f46d12f0f410063f21d3964f3dc459c3277f48'}
 assert all(digest(f)==h for f,h in toolpins.items());version=subprocess.check_output([swift,'--version']).decode().strip();assert 'Swift version 6.2.3' in version
 pins=[digest(f)for f in(exe,dur,ref)];counts=collections.Counter();rng=random.Random(73117);edges=[MIN,MIN+1,-9007199254740993,-64,-1,0,1,7,63,64,9007199254740993,MAX]+[rng.randint(MIN,MAX)for _ in range(7)];rows=[(n,t)for n in ('f','precedence','test')for t in itertools.product(edges,repeat=2)]+[('consts',()),('main',())]
 with tempfile.TemporaryDirectory()as td:
  root=Path(td);common=[swift,'-swift-version','6','-warnings-as-errors','-module-cache-path',root/'cache','-parse-as-library']
  def call(b,*args,reject=False):
   p=subprocess.run([b,'typed',*args],cwd=root,capture_output=True,timeout=60)
   if reject:assert p.returncode and not p.stdout and p.stderr,(args,p.returncode,p.stdout,p.stderr)
   else:assert p.returncode==0 and not p.stderr,(args,p.returncode,p.stdout,p.stderr)
   return p.stdout
  def compile_swift(source,driver,out,generated=False,opt='-Onone',reject=False):
   p=subprocess.run([*common,*(['-D','DUR_LIBRARY']if generated else []),opt,source,driver,'-o',out],capture_output=True,timeout=120)
   if reject:assert p.returncode and not out.exists();return p.stdout+p.stderr
   assert not p.returncode,(p.stdout,p.stderr)
  expected,_=exact_capability_append(call(ref,'capabilities'),None,allow_local_scalar_loans_delta=allow_local_scalar_loans_delta,allow_swift_import_delta=not reference_supports_swift_import,allow_local_shared_reborrows_delta=allow_local_shared_reborrows_delta,allow_zig_import_delta=allow_zig_import_delta,allow_scoped_scalar_loans_delta=allow_scoped_scalar_loans_delta,allow_cpp_import_delta=allow_cpp_import_delta,allow_project_dependency_intent_delta=allow_project_dependency_intent_delta,allow_terminal_branch_loans_delta=allow_terminal_branch_loans_delta,allow_wat_import_delta=allow_wat_import_delta,allow_project_dependency_activation_delta=allow_project_dependency_activation_delta,allow_project_source_import_rust_delta=allow_project_source_import_rust_delta,allow_project_dependency_resolution_delta=allow_project_dependency_resolution_delta,allow_project_source_import_c_delta=allow_project_source_import_c_delta,allow_project_dependency_graph_resolution_delta=allow_project_dependency_graph_resolution_delta,allow_project_python_delta=allow_project_python_delta,allow_project_dependency_graph_lock_delta=allow_project_dependency_graph_lock_delta,allow_project_python_trinity_delta=allow_project_python_trinity_delta,allow_package_metadata_delta=allow_package_metadata_delta,allow_python_project_source_import_delta=allow_python_project_source_import_delta,allow_registry_metadata_delta=allow_registry_metadata_delta,allow_project_javascript_delta=allow_project_javascript_delta,allow_project_typescript_delta=allow_project_typescript_delta,allow_typescript_project_source_import_delta=allow_typescript_project_source_import_delta,allow_multi_static_traits_delta=allow_multi_static_traits_delta,allow_javascript_project_source_import_delta=allow_javascript_project_source_import_delta,allow_static_trait_defaults_delta=allow_static_trait_defaults_delta,allow_generic_static_trait_delta=allow_generic_static_trait_delta,allow_project_cpp_delta=allow_project_cpp_delta,allow_project_cpp_trinity_delta=allow_project_cpp_trinity_delta,allow_generic_receiver_chains_delta=allow_generic_receiver_chains_delta,allow_cpp_project_source_import_delta=allow_cpp_project_source_import_delta,allow_nonterminal_branch_loans_delta=allow_nonterminal_branch_loans_delta,allow_project_kotlin_delta=allow_project_kotlin_delta,allow_shadowed_scalar_loans_delta=allow_shadowed_scalar_loans_delta);assert call(exe,'capabilities')==call(dur,'capabilities')==expected
  for mut in (False,True):
   wd=root/str(mut);wd.mkdir();f=wd/'Original.swift';f.write_text(SOURCE.replace('a ^ Int64(19)','a ^ Int64(23)')if mut else SOURCE);before=snap(wd);out=wd/'imported.dur'
   if reference_supports_swift_import:prior=call(ref,'import-source',f,'--from','swift')
   else:call(ref,'import-source',f,'--from','swift','--out',out,reject=True);counts['prior_refused']+=1
   assert snap(wd)==before
   source=call(exe,'import-source',f,'--from','swift');assert call(dur,'import-source',f,'--from','swift')==source
   if reference_supports_swift_import:assert source==prior;counts['prior_source_exact']+=1
   out.write_bytes(source);wire=wd/'source.durir';wire.write_bytes(call(exe,'ir',out));assert call(dur,'ir',out)==wire.read_bytes()==call(exe,'ir',wire)
   if reference_supports_swift_import:assert call(ref,'ir',out)==wire.read_bytes();counts['prior_wire_exact']+=1
   recovered=wd/'recovered.dur';recovered.write_bytes(call(exe,'recover',wire));assert a.structural(call(exe,'ir',recovered))==a.structural(wire.read_bytes())
   want=[oracle(n,p,mut)for n,p in rows]
   def check(k,v):
    assert len(v)==len(want)and all(a.same(x,y)for x,y in zip(v,want)),(k,[(x,y)for x,y in zip(v,want)if not a.same(x,y)][:5]);counts[('mutant_'if mut else 'original_')+k]+=len(v)
    if mut:counts['expected_changes']+=sum(oracle(n,p,False)!=w for(n,p),w in zip(rows,want))
   for b,p in ((exe,out),(exe,wire),(exe,recovered),(dur,wire)):check('vm',[a.value(a.vm(b,p,a.Case(n,args,w)))for (n,args),w in zip(rows,want)])
   g=wd/'Generated.swift';g.write_bytes(call(exe,'convert',wire,'--to','swift'))
   for generated,path in ((False,f),(True,g)):
    driver=wd/'Driver.swift'
    body='private func callEntry() -> Int64 { return main() }\n'if not generated else ''
    body+='@main struct Driver { static func main() '+('throws 'if generated else '')+'{ while let line = readLine() { let r = line.split(separator: " "); switch r[0] {\n'
    for name in ('f','precedence','test','consts','main'):
     args='Int64(r[1])!, Int64(r[2])!'if name in ('f','precedence','test')else ''
     callee=('dur_fn_'+name)if generated else ('callEntry'if name=='main'else name)
     body+=f'case "{name}": print('+('try 'if generated else '')+f'{callee}({args}));\n'
    body+='default: fatalError("invalid row")\n}}}}\n'
    driver.write_text(body);data=''.join(' '.join([n,*map(str,aa)])+'\n'for n,aa in rows)
    for opt in ('-Onone','-O'):
     binary=wd/(('generated'if generated else 'original')+opt);compile_swift(path,driver,binary,generated,opt);counts['native_compiles']+=1
     p=subprocess.run([binary],input=data,text=True,capture_output=True,timeout=120);assert not p.returncode and not p.stderr,(p.stdout[:200],p.stderr)
     check(('native_generated_swift'if generated else 'native_original_swift')+opt,[x=='true'if x in ('true','false')else int(x)for x in p.stdout.splitlines()])
   for args in (('import-source',g,'--from','swift'),('import',g,'--from','swift','--ir',wire)):
    before=snap(wd);call(exe,*args,'--out',wd/'absent.dur',reject=True);assert snap(wd)==before;counts['no_metadata_or_wrapper_import']+=1
  invalid=[
   'func f(_ a: Int64, _ b: Int64) -> Int64 { return a^ b; }',
   'func f(_ a: Int64) -> Int64 { var x: Int64 = a; if (a < Int64(0)) { x = Int64(1); } else { x = Int64(2); } return x; }',
   'func f(_ a: Int64, _ b: Int64) -> Bool { return a < b == true; }']
  driver=root/'NativeControl.swift';driver.write_text('@main struct Driver { static func main() {} }\n')
  for i,s in enumerate(invalid):
   f=root/f'Invalid{i}.swift';f.write_text(s);msg=compile_swift(f,driver,root/f'invalid{i}',reject=True);assert b'error:'in msg,msg
   before=snap(root)
   for b in (exe,dur):call(b,'import-source',f,'--from','swift','--out',root/'absent.dur',reject=True);assert snap(root)==before;counts['actual_native_invalid_refused_no_write']+=1
  trap=root/'Trap.swift';trap.write_text('func f(_ x: Int64) -> Int64 { return x + Int64(1); }\n')
  driver.write_text('@main struct Driver { static func main() { print(f(Int64.max)) } }\n');binary=root/'trap';compile_swift(trap,driver,binary)
  def no_core():resource.setrlimit(resource.RLIMIT_CORE,(0,0))
  p=subprocess.run([binary],capture_output=True,timeout=30,env=dict(os.environ,SWIFT_BACKTRACE='enable=no'),preexec_fn=no_core);assert p.returncode!=0 and not p.stdout,(p.returncode,p.stdout,p.stderr)
  before=snap(root)
  for b in (exe,dur):call(b,'import-source',trap,'--from','swift','--out',root/'absent.dur',reject=True);assert snap(root)==before;counts['actual_native_dynamic_trap_refused_no_write']+=1
  wrap=root/'Wrap.swift';wrap.write_text('func f(_ x: Int64) -> Int64 { return x &+ Int64(1); }\n');binary=root/'wrap';compile_swift(wrap,driver,binary)
  raw=subprocess.check_output([binary],text=True,timeout=30);assert raw.strip()==str(MIN)
  before=snap(root)
  for b in (exe,dur):call(b,'import-source',wrap,'--from','swift','--out',root/'absent.dur',reject=True);assert snap(root)==before;counts['actual_native_wrapping_refused_no_write']+=1
  bad=['func f(_ x: Int64) -> Int64 { return x << Int64(1); }','func f(_ x: Int64) -> Int64 { return x &+ Int64(1); }','func f(_ x: Int) -> Int64 { return Int64(42); }','func f(_ x: Int64?) -> Int64 { return Int64(42); }','func f(_ x: Int64) -> Int64 { let y = x; return y; }','func f(_ x: Int64) -> Int64 { val y: Int64 = x; return y; }','import Foundation\nfunc main() -> Int64 { return Int64(42); }','func main() -> Int64 { return Int64(9223372036854775807) + Int64(1); }']
  for i,s in enumerate(bad):
   f=root/f'Bad{i}.swift';f.write_text(s);before=snap(root)
   for b in (exe,dur):call(b,'import-source',f,'--from','swift','--out',root/'absent.dur',reject=True);assert snap(root)==before;counts['unsupported_no_write']+=1
 assert [digest(f)for f in(exe,dur,ref)]==pins and all(digest(f)==h for f,h in toolpins.items())
 return dict(candidate_sha256=pins[0],dur_sha256=pins[1],reference_sha256=pins[2],tool_sha256={f.name:h for f,h in toolpins.items()},swift_version=version,counts=dict(counts),proof=False,unexpected=0)
if __name__=='__main__':
 p=argparse.ArgumentParser()
 for n in ('dur','genesis','reference','swiftc','archive','report'):p.add_argument('--'+n,type=Path,required=True)
 p.add_argument('--allow-local-scalar-loans-delta',action='store_true');p.add_argument('--allow-local-shared-reborrows-delta',action='store_true');p.add_argument('--allow-zig-import-delta',action='store_true');p.add_argument('--allow-scoped-scalar-loans-delta',action='store_true');p.add_argument('--allow-cpp-import-delta',action='store_true');p.add_argument('--allow-project-dependency-intent-delta',action='store_true');p.add_argument('--allow-terminal-branch-loans-delta',action='store_true');p.add_argument('--allow-wat-import-delta',action='store_true');p.add_argument('--allow-project-dependency-activation-delta',action='store_true');p.add_argument('--allow-project-source-import-rust-delta',action='store_true');p.add_argument('--allow-project-dependency-resolution-delta',action='store_true');p.add_argument('--reference-supports-swift-import',action='store_true');p.add_argument('--allow-project-source-import-c-delta',action='store_true');p.add_argument('--allow-project-dependency-graph-resolution-delta',action='store_true');p.add_argument('--allow-project-python-delta',action='store_true');p.add_argument('--allow-project-dependency-graph-lock-delta',action='store_true');p.add_argument("--allow-project-python-trinity-delta",action="store_true");p.add_argument("--allow-package-metadata-delta",action="store_true");p.add_argument("--allow-python-project-source-import-delta",action="store_true");p.add_argument("--allow-registry-metadata-delta",action="store_true");p.add_argument("--allow-project-javascript-delta",action="store_true");p.add_argument("--allow-project-typescript-delta",action="store_true");p.add_argument("--allow-typescript-project-source-import-delta",action="store_true");p.add_argument("--allow-multi-static-traits-delta",action="store_true");p.add_argument("--allow-javascript-project-source-import-delta",action="store_true");p.add_argument("--allow-static-trait-defaults-delta",action="store_true");p.add_argument("--allow-generic-static-trait-delta",action="store_true");p.add_argument("--allow-project-cpp-delta",action="store_true");p.add_argument("--allow-project-cpp-trinity-delta",action="store_true");p.add_argument("--allow-generic-receiver-chains-delta",action="store_true");p.add_argument("--allow-cpp-project-source-import-delta",action="store_true");p.add_argument("--allow-nonterminal-branch-loans-delta",action="store_true");p.add_argument("--allow-project-kotlin-delta",action="store_true");p.add_argument("--allow-shadowed-scalar-loans-delta",action="store_true");u=p.parse_args();u.report.write_text(json.dumps(qualify(u.genesis.resolve(),u.dur.resolve(),u.reference.resolve(),u.swiftc.absolute(),u.archive.resolve(),u.allow_local_scalar_loans_delta,u.reference_supports_swift_import,u.allow_local_shared_reborrows_delta,u.allow_zig_import_delta,u.allow_scoped_scalar_loans_delta,u.allow_cpp_import_delta,u.allow_project_dependency_intent_delta,u.allow_terminal_branch_loans_delta,u.allow_wat_import_delta,u.allow_project_dependency_activation_delta,u.allow_project_source_import_rust_delta,u.allow_project_dependency_resolution_delta,u.allow_project_source_import_c_delta,u.allow_project_dependency_graph_resolution_delta,u.allow_project_python_delta,u.allow_project_dependency_graph_lock_delta,allow_project_python_trinity_delta=u.allow_project_python_trinity_delta,allow_package_metadata_delta=u.allow_package_metadata_delta,allow_python_project_source_import_delta=u.allow_python_project_source_import_delta,allow_registry_metadata_delta=u.allow_registry_metadata_delta,allow_project_javascript_delta=u.allow_project_javascript_delta,allow_project_typescript_delta=u.allow_project_typescript_delta,allow_typescript_project_source_import_delta=u.allow_typescript_project_source_import_delta,allow_multi_static_traits_delta=u.allow_multi_static_traits_delta,allow_javascript_project_source_import_delta=u.allow_javascript_project_source_import_delta,allow_static_trait_defaults_delta=u.allow_static_trait_defaults_delta,allow_generic_static_trait_delta=u.allow_generic_static_trait_delta,allow_project_cpp_delta=u.allow_project_cpp_delta,allow_project_cpp_trinity_delta=u.allow_project_cpp_trinity_delta,allow_generic_receiver_chains_delta=u.allow_generic_receiver_chains_delta,allow_cpp_project_source_import_delta=u.allow_cpp_project_source_import_delta,allow_nonterminal_branch_loans_delta=u.allow_nonterminal_branch_loans_delta,allow_project_kotlin_delta=u.allow_project_kotlin_delta,allow_shadowed_scalar_loans_delta=u.allow_shadowed_scalar_loans_delta),indent=2)+'\n')
