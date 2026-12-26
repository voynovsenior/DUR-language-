#!/usr/bin/env python3
"""Independent differential for constrained Kotlin source import; finite observations only."""
import argparse,collections,hashlib,itertools,json,os,random,subprocess,tempfile
from pathlib import Path
import acceptance32 as a
from acceptance46_registry import snap
from acceptance53_js_independent import exact_capability_append
MIN=-(1<<63);MAX=(1<<63)-1
SOURCE="""fun f(a:Long,b:Long):Long { var x:Long=a xor 19L; if (b<0L){x=x and b;} else {x=x or b;}
 return x xor 7L; }
fun test(a:Long,b:Long):Boolean { return (a xor b)>0L || a==b; }
fun consts():Long { return (-9223372036854775807L-1L) % 7L; }
fun main():Long { return f(42L,0L); }
"""
def oracle(n,aa,mut):
 if n=='f':
  a,b=aa;x=a^(23 if mut else 19);return (x&b if b<0 else x|b)^7
 if n=='test':a,b=aa;return (a^b)>0 or a==b
 if n=='consts':return -1
 if n=='main':return (42^(23 if mut else 19))^7
 raise AssertionError(n)
def digest(f):return hashlib.sha256(f.read_bytes()).hexdigest()
def qualify(exe,dur,ref,java,kotlinc,archive,allow_checked_array_get_delta=False,reference_supports_kotlin_import=False,host_java21=False,allow_guarded_dynamic_range_delta=False,allow_csharp_import_delta=False,allow_local_scalar_loans_delta=False,allow_swift_import_delta=False,allow_local_shared_reborrows_delta=False,allow_zig_import_delta=False,allow_scoped_scalar_loans_delta=False,allow_cpp_import_delta=False,allow_project_dependency_intent_delta=False,allow_terminal_branch_loans_delta=False,allow_wat_import_delta=False,allow_project_dependency_activation_delta=False,allow_project_source_import_rust_delta=False,allow_project_dependency_resolution_delta=False,allow_project_source_import_c_delta=False,allow_project_dependency_graph_resolution_delta=False,allow_project_python_delta=False,allow_project_dependency_graph_lock_delta=False,allow_project_python_trinity_delta=False,allow_package_metadata_delta=False,allow_python_project_source_import_delta=False,allow_registry_metadata_delta=False,allow_project_javascript_delta=False,allow_project_typescript_delta=False,allow_typescript_project_source_import_delta=False,allow_multi_static_traits_delta=False,allow_javascript_project_source_import_delta=False,allow_static_trait_defaults_delta=False,allow_generic_static_trait_delta=False,allow_project_cpp_delta=False,allow_project_cpp_trinity_delta=False,allow_generic_receiver_chains_delta=False,allow_cpp_project_source_import_delta=False,allow_nonterminal_branch_loans_delta=False,allow_project_kotlin_delta=False,allow_shadowed_scalar_loans_delta=False):
 pins=[digest(f)for f in(exe,dur,ref,java,kotlinc,archive)];assert pins[4]=='90750c977cc043dd2b05c69dd4e052c10377554925dd5a155e74ef732be28c7d' and pins[5]=='a623871f1cd9c938946948b70ef9170879f0758043885bbd30c32f024e511714'
 assert b'kotlinc-jvm 2.2.21' in subprocess.check_output([kotlinc,'-version'],stderr=subprocess.STDOUT)
 jroot=java.parent.parent;std=kotlinc.parent.parent/'lib/kotlin-stdlib.jar';assert digest(std)=='6558a3d233da56a20934b32159f9db5f86ed5816ef098f78a2c223dc6abb79dd';assert subprocess.check_output([java,'-m','jdk.compiler/com.sun.tools.javac.Main','-version'],stderr=subprocess.STDOUT).startswith(b'javac 21')
 kp={kotlinc.parent.parent/'lib/kotlin-compiler.jar':'0885d5546e3a18d8509ae99aaf735decc7b88e0c33fc0287b5f74bc085a7cff5',std:'6558a3d233da56a20934b32159f9db5f86ed5816ef098f78a2c223dc6abb79dd'}
 assert all(digest(f)==h for f,h in kp.items())
 jfiles=[java,jroot/'lib/modules',jroot/'release'];jfiles.extend(f for f in (jroot/'lib/server/libjvm.so',jroot/'lib/server/libjvm.dylib',jroot/'bin/server/jvm.dll')if f.is_file());assert len(jfiles)==4
 jp={str(f.relative_to(jroot)):digest(f)for f in jfiles}
 if not host_java21:assert jp=={'bin/java':'4b384afb65f3d79edb5b8d0a089e7d50073c954e7a0b2775fc4c47ca50355d70','lib/modules':'04c6a3549da9ce4b86d5c84c786709531dec5cb1f28389b719ec64bd75e023ac','release':'7c62f38a96da5ad023e5884844cf1b64b05d01b346065ae234d3b330995a7a11','lib/server/libjvm.so':'62f54c53f8befe1cb98609dbca52fd70088f86656ccbcbb8d76328af1b7e6eea'}
 env=dict(os.environ,JAVA_HOME=str(jroot));[env.pop(k,None)for k in ('JAVA_TOOL_OPTIONS','_JAVA_OPTIONS','JDK_JAVA_OPTIONS')]
 counts=collections.Counter();rng=random.Random(71100);edges=[MIN,MIN+1,-9007199254740993,-64,-1,0,1,7,63,64,9007199254740993,MAX]+[rng.randint(MIN,MAX)for _ in range(7)];rows=[(n,t)for n in ('f','test')for t in itertools.product(edges,repeat=2)]+[('consts',()),('main',())]
 with tempfile.TemporaryDirectory()as td:
  root=Path(td)
  def call(b,*args,reject=False):
   p=subprocess.run([b,'typed',*args],cwd=root,capture_output=True,timeout=60)
   if reject:assert p.returncode and not p.stdout and p.stderr,(args,p.returncode,p.stdout,p.stderr)
   else:assert p.returncode==0 and not p.stderr,(args,p.returncode,p.stdout,p.stderr)
   return p.stdout
  expected,_=exact_capability_append(call(ref,'capabilities'),None,allow_checked_array_get_delta=allow_checked_array_get_delta,allow_kotlin_import_delta=not reference_supports_kotlin_import,allow_guarded_dynamic_range_delta=allow_guarded_dynamic_range_delta,allow_csharp_import_delta=allow_csharp_import_delta,allow_local_scalar_loans_delta=allow_local_scalar_loans_delta,allow_swift_import_delta=allow_swift_import_delta,allow_local_shared_reborrows_delta=allow_local_shared_reborrows_delta,allow_zig_import_delta=allow_zig_import_delta,allow_scoped_scalar_loans_delta=allow_scoped_scalar_loans_delta,allow_cpp_import_delta=allow_cpp_import_delta,allow_project_dependency_intent_delta=allow_project_dependency_intent_delta,allow_terminal_branch_loans_delta=allow_terminal_branch_loans_delta,allow_wat_import_delta=allow_wat_import_delta,allow_project_dependency_activation_delta=allow_project_dependency_activation_delta,allow_project_source_import_rust_delta=allow_project_source_import_rust_delta,allow_project_dependency_resolution_delta=allow_project_dependency_resolution_delta,allow_project_source_import_c_delta=allow_project_source_import_c_delta,allow_project_dependency_graph_resolution_delta=allow_project_dependency_graph_resolution_delta,allow_project_python_delta=allow_project_python_delta,allow_project_dependency_graph_lock_delta=allow_project_dependency_graph_lock_delta,allow_project_python_trinity_delta=allow_project_python_trinity_delta,allow_package_metadata_delta=allow_package_metadata_delta,allow_python_project_source_import_delta=allow_python_project_source_import_delta,allow_registry_metadata_delta=allow_registry_metadata_delta,allow_project_javascript_delta=allow_project_javascript_delta,allow_project_typescript_delta=allow_project_typescript_delta,allow_typescript_project_source_import_delta=allow_typescript_project_source_import_delta,allow_multi_static_traits_delta=allow_multi_static_traits_delta,allow_javascript_project_source_import_delta=allow_javascript_project_source_import_delta,allow_static_trait_defaults_delta=allow_static_trait_defaults_delta,allow_generic_static_trait_delta=allow_generic_static_trait_delta,allow_project_cpp_delta=allow_project_cpp_delta,allow_project_cpp_trinity_delta=allow_project_cpp_trinity_delta,allow_generic_receiver_chains_delta=allow_generic_receiver_chains_delta,allow_cpp_project_source_import_delta=allow_cpp_project_source_import_delta,allow_nonterminal_branch_loans_delta=allow_nonterminal_branch_loans_delta,allow_project_kotlin_delta=allow_project_kotlin_delta,allow_shadowed_scalar_loans_delta=allow_shadowed_scalar_loans_delta);assert call(exe,'capabilities')==call(dur,'capabilities')==expected
  for mut in (False,True):
   wd=root/str(mut);wd.mkdir();f=wd/'Original.kt';f.write_text(SOURCE.replace('xor 19L','xor 23L').replace('else {x=x or b;}\n return','else {x=x or b;}; return')if mut else SOURCE);before=snap(wd);out=wd/'imported.dur'
   if reference_supports_kotlin_import:prior=call(ref,'import-source',f,'--from','kotlin')
   else:call(ref,'import-source',f,'--from','kotlin','--out',out,reject=True);counts['prior_refused']+=1
   assert snap(wd)==before
   source=call(exe,'import-source',f,'--from','kotlin');assert call(dur,'import-source',f,'--from','kotlin')==source
   if reference_supports_kotlin_import:assert source==prior;counts['prior_source_exact']+=1
   out.write_bytes(source);wire=wd/'source.durir';wire.write_bytes(call(exe,'ir',out));assert call(dur,'ir',out)==wire.read_bytes()==call(exe,'ir',wire)
   if reference_supports_kotlin_import:assert call(ref,'ir',out)==wire.read_bytes();counts['prior_wire_exact']+=1
   recovered=wd/'recovered.dur';recovered.write_bytes(call(exe,'recover',wire));assert a.structural(call(exe,'ir',recovered))==a.structural(wire.read_bytes())
   want=[oracle(n,p,mut)for n,p in rows]
   def check(k,v):
    assert len(v)==len(want)and all(a.same(x,y)for x,y in zip(v,want)),(k,[(x,y)for x,y in zip(v,want)if not a.same(x,y)][:5]);counts[('mutant_'if mut else 'original_')+k]+=len(v)
    if mut:counts['expected_changes']+=sum(oracle(n,p,False)!=w for(n,p),w in zip(rows,want))
   for b,p in ((exe,out),(exe,wire),(exe,recovered),(dur,wire)):check('vm',[a.value(a.vm(b,p,a.Case(n,args,w)))for (n,args),w in zip(rows,want)])
   g=wd/'Generated.kt';g.write_bytes(call(exe,'convert',wire,'--to','kotlin'))
   for generated,path in ((False,f),(True,g)):
    driver=wd/'Driver.kt';classes=wd/('generated'if generated else 'original');target=lambda name:('DurProgram.dur_fn_'+name)if generated else name
    body='object Driver{ @JvmStatic fun main(args:Array<String>){ while(true){val r=readlnOrNull()?.split(" ") ?: break; when(r[0]){'
    for name in ('f','test','consts','main'):
     args='r[1].toLong(),r[2].toLong()'if name in ('f','test')else ''
     callee='callMain'if name=='main'and not generated else target(name)
     body+=f'"{name}"->println({callee}({args}));'
    body+='else->error("invalid row") } } } }'
    if not generated:body='fun callMain():Long=main()\n'+body
    driver.write_text(body);p=subprocess.run([kotlinc,'-Werror','-jvm-target','21','-d',classes,path,driver],env=env,capture_output=True,timeout=120);assert p.returncode==0,(p.stdout,p.stderr);counts['native_compiles']+=1
    data=''.join(' '.join([n,*map(str,aa)])+'\n'for n,aa in rows)
    for flags in ([],['-Xint']):
     p=subprocess.run([java,*flags,'-cp',os.pathsep.join(map(str,(classes,std))),'Driver'],input=data,text=True,env=env,capture_output=True,timeout=120);assert p.returncode==0 and not p.stderr,(p.stdout[:200],p.stderr)
     check('native_generated_kotlin'if generated else 'native_original_kotlin',[x=='true'if x in ('true','false')else int(x)for x in p.stdout.splitlines()])
   for args in (('import-source',g,'--from','kotlin'),('import',g,'--from','kotlin','--ir',wire)):
    before=snap(wd);call(exe,*args,'--out',wd/'absent.dur',reject=True);assert snap(wd)==before;counts['no_metadata_or_wrapper_import']+=1
  invalid_join=SOURCE.replace('else {x=x or b;}\n return','else {x=x or b;} return')
  invalid=root/'InvalidJoin.kt';invalid.write_text(invalid_join);classes=root/'invalid-classes'
  compiler_result=subprocess.run([kotlinc,'-Werror','-jvm-target','21','-d',classes,invalid],env=env,capture_output=True,timeout=120)
  assert compiler_result.returncode!=0 and b'Unexpected tokens' in compiler_result.stderr,compiler_result.stderr
  before=snap(root)
  for b in (exe,dur):call(b,'import-source',invalid,'--from','kotlin','--out',root/'absent.dur',reject=True);assert snap(root)==before;counts['actual_native_invalid_join_refused_no_write']+=1
  bad=['fun f(x:Long):Long{return x+1L;}','fun f(x:Long):Long{return x shl 1;}','fun f(x:Int):Long{return 42L;}','fun f(x:Long?):Long{return 42L;}','fun f(x:Long):Long{return x.inv();}','fun f(x:Long):Long{return x//bad\n;}','fun f(x:Long):Long{val y=x;return y;}','fun f(x:Long):Long{return 01L;}','package example\nfun main():Long{return 42L;}','fun main():Long{return 9223372036854775807L+1L;}']
  for i,s in enumerate(bad):
   f=root/f'bad{i}.kt';f.write_text(s);before=snap(root)
   for b in (exe,dur):call(b,'import-source',f,'--from','kotlin','--out',root/'absent.dur',reject=True);assert snap(root)==before;counts['unsupported_no_write']+=1
 assert [digest(f)for f in(exe,dur,ref,java,kotlinc,archive)]==pins and all(digest(f)==h for f,h in kp.items()) and {str(f.relative_to(jroot)):digest(f)for f in jfiles}==jp
 return dict(candidate_sha256=pins[0],dur_sha256=pins[1],reference_sha256=pins[2],java_sha256=pins[3],kotlinc_sha256=pins[4],archive_sha256=pins[5],java_mode='actual-host-jdk21'if host_java21 else 'exact-local-jdk21',java_tool_pins=jp,kotlin_tool_pins={f.name:h for f,h in kp.items()},counts=dict(counts),proof=False,unexpected=0)
if __name__=='__main__':
 p=argparse.ArgumentParser()
 for n in ('dur','genesis','reference','java','kotlinc','archive','report'):p.add_argument('--'+n,type=Path,required=True)
 p.add_argument('--allow-guarded-dynamic-range-delta',action='store_true');p.add_argument('--allow-csharp-import-delta',action='store_true');p.add_argument('--allow-local-scalar-loans-delta',action='store_true');p.add_argument('--allow-swift-import-delta',action='store_true');p.add_argument('--allow-local-shared-reborrows-delta',action='store_true');p.add_argument('--allow-zig-import-delta',action='store_true');p.add_argument('--allow-scoped-scalar-loans-delta',action='store_true');p.add_argument('--allow-cpp-import-delta',action='store_true');p.add_argument('--allow-project-dependency-intent-delta',action='store_true');p.add_argument('--allow-terminal-branch-loans-delta',action='store_true');p.add_argument('--allow-wat-import-delta',action='store_true');p.add_argument('--allow-project-dependency-activation-delta',action='store_true');p.add_argument('--allow-project-source-import-rust-delta',action='store_true');p.add_argument('--allow-project-dependency-resolution-delta',action='store_true');p.add_argument('--host-java21',action='store_true');p.add_argument('--allow-checked-array-get-delta',action='store_true');p.add_argument('--reference-supports-kotlin-import',action='store_true');p.add_argument('--allow-project-source-import-c-delta',action='store_true');p.add_argument('--allow-project-dependency-graph-resolution-delta',action='store_true');p.add_argument('--allow-project-python-delta',action='store_true');p.add_argument('--allow-project-dependency-graph-lock-delta',action='store_true');p.add_argument("--allow-project-python-trinity-delta",action="store_true");p.add_argument("--allow-package-metadata-delta",action="store_true");p.add_argument("--allow-python-project-source-import-delta",action="store_true");p.add_argument("--allow-registry-metadata-delta",action="store_true");p.add_argument("--allow-project-javascript-delta",action="store_true");p.add_argument("--allow-project-typescript-delta",action="store_true");p.add_argument("--allow-typescript-project-source-import-delta",action="store_true");p.add_argument("--allow-multi-static-traits-delta",action="store_true");p.add_argument("--allow-javascript-project-source-import-delta",action="store_true");p.add_argument("--allow-static-trait-defaults-delta",action="store_true");p.add_argument("--allow-generic-static-trait-delta",action="store_true");p.add_argument("--allow-project-cpp-delta",action="store_true");p.add_argument("--allow-project-cpp-trinity-delta",action="store_true");p.add_argument("--allow-generic-receiver-chains-delta",action="store_true");p.add_argument("--allow-cpp-project-source-import-delta",action="store_true");p.add_argument("--allow-nonterminal-branch-loans-delta",action="store_true");p.add_argument("--allow-project-kotlin-delta",action="store_true");p.add_argument("--allow-shadowed-scalar-loans-delta",action="store_true");u=p.parse_args();u.report.write_text(json.dumps(qualify(u.genesis.resolve(),u.dur.resolve(),u.reference.resolve(),u.java.resolve(),u.kotlinc.resolve(),u.archive.resolve(),u.allow_checked_array_get_delta,u.reference_supports_kotlin_import,u.host_java21,u.allow_guarded_dynamic_range_delta,u.allow_csharp_import_delta,u.allow_local_scalar_loans_delta,u.allow_swift_import_delta,u.allow_local_shared_reborrows_delta,u.allow_zig_import_delta,u.allow_scoped_scalar_loans_delta,u.allow_cpp_import_delta,u.allow_project_dependency_intent_delta,u.allow_terminal_branch_loans_delta,u.allow_wat_import_delta,u.allow_project_dependency_activation_delta,u.allow_project_source_import_rust_delta,u.allow_project_dependency_resolution_delta,u.allow_project_source_import_c_delta,u.allow_project_dependency_graph_resolution_delta,u.allow_project_python_delta,u.allow_project_dependency_graph_lock_delta,allow_project_python_trinity_delta=u.allow_project_python_trinity_delta,allow_package_metadata_delta=u.allow_package_metadata_delta,allow_python_project_source_import_delta=u.allow_python_project_source_import_delta,allow_registry_metadata_delta=u.allow_registry_metadata_delta,allow_project_javascript_delta=u.allow_project_javascript_delta,allow_project_typescript_delta=u.allow_project_typescript_delta,allow_typescript_project_source_import_delta=u.allow_typescript_project_source_import_delta,allow_multi_static_traits_delta=u.allow_multi_static_traits_delta,allow_javascript_project_source_import_delta=u.allow_javascript_project_source_import_delta,allow_static_trait_defaults_delta=u.allow_static_trait_defaults_delta,allow_generic_static_trait_delta=u.allow_generic_static_trait_delta,allow_project_cpp_delta=u.allow_project_cpp_delta,allow_project_cpp_trinity_delta=u.allow_project_cpp_trinity_delta,allow_generic_receiver_chains_delta=u.allow_generic_receiver_chains_delta,allow_cpp_project_source_import_delta=u.allow_cpp_project_source_import_delta,allow_nonterminal_branch_loans_delta=u.allow_nonterminal_branch_loans_delta,allow_project_kotlin_delta=u.allow_project_kotlin_delta,allow_shadowed_scalar_loans_delta=u.allow_shadowed_scalar_loans_delta),indent=2)+'\n')
