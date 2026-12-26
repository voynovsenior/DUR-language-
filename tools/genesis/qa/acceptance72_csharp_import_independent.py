#!/usr/bin/env python3
"""Independent constrained C# source-only entry, actual native Roslyn/CoreCLR finite checks."""
import argparse,collections,hashlib,itertools,json,random,subprocess,tempfile
from pathlib import Path
import acceptance32 as a
from acceptance46_registry import snap
from acceptance53_js_independent import exact_capability_append
MIN=-(1<<63);MAX=(1<<63)-1
SOURCE="""public static class ScalarProgram {
 public static long f(long a,long b){long x=a^19L;if(b<0L){x&=b;}else{x|=b;}return x^7L;}
 public static long precedence(long a,long b){return a | b & 7L ^ 3L;}
 public static bool test(long a,long b){return (a^b)>0L || a==b;}
 public static long consts(){return -9223372036854775807L-1L;}
 public static long main(){return f(42L,0L);}
}
"""
def oracle(n,aa,mut):
 if n=='f':
  a,b=aa;x=a^(23 if mut else 19);return (x&b if b<0 else x|b)^7
 if n=='precedence':a,b=aa;return a|((b&7)^3)
 if n=='test':a,b=aa;return (a^b)>0 or a==b
 if n=='consts':return MIN
 if n=='main':return (42^(23 if mut else 19))^7
 raise AssertionError(n)
def digest(f):return hashlib.sha256(f.read_bytes()).hexdigest()
def qualify(exe,dur,ref,dotnet,archive,allow_guarded_dynamic_range_delta=False,reference_supports_csharp_import=False,allow_local_scalar_loans_delta=False,allow_swift_import_delta=False,allow_local_shared_reborrows_delta=False,allow_zig_import_delta=False,allow_scoped_scalar_loans_delta=False,allow_cpp_import_delta=False,allow_project_dependency_intent_delta=False,allow_terminal_branch_loans_delta=False,allow_wat_import_delta=False,allow_project_dependency_activation_delta=False,allow_project_source_import_rust_delta=False,allow_project_dependency_resolution_delta=False,allow_project_source_import_c_delta=False,allow_project_dependency_graph_resolution_delta=False,allow_project_python_delta=False,allow_project_dependency_graph_lock_delta=False,allow_project_python_trinity_delta=False,allow_package_metadata_delta=False,allow_python_project_source_import_delta=False,allow_registry_metadata_delta=False,allow_project_javascript_delta=False,allow_project_typescript_delta=False,allow_typescript_project_source_import_delta=False,allow_multi_static_traits_delta=False,allow_javascript_project_source_import_delta=False,allow_static_trait_defaults_delta=False,allow_generic_static_trait_delta=False,allow_project_cpp_delta=False,allow_project_cpp_trinity_delta=False,allow_generic_receiver_chains_delta=False,allow_cpp_project_source_import_delta=False,allow_nonterminal_branch_loans_delta=False,allow_project_kotlin_delta=False,allow_shadowed_scalar_loans_delta=False):
 sdk=dotnet.parent;csc=sdk/'sdk/10.0.405/Roslyn/bincore/csc.dll';rt=sdk/'shared/Microsoft.NETCore.App/10.0.16';refs=sorted((sdk/'packs/Microsoft.NETCore.App.Ref/10.0.16/ref/net10.0').glob('*.dll'))
 toolpins={archive:'503f51433c556f1e9c7dacfd2f30d0c77fa4a4d0d9fb0d80859255a15f7fd56f',dotnet:'288647045e707e5f1bdb1123049f41bbbe676431ecfbcd42fe9ae7a6ec4e9faf',csc:'0136e1d934fb500b2390b3ebf4aaaf0758fcb69fd9ffacd11cabaa3aa16e46b8',rt/'libcoreclr.so':'c748a894a435e6665ede96cec5e25a4d1ab0be845adf74578ce93cf50c3934a3',rt/'System.Private.CoreLib.dll':'cf83ea343eff6c46193cfc4dce02480338cb34a620e00e8d47452424d3ae52d8'}
 assert refs and all(digest(f)==h for f,h in toolpins.items());assert subprocess.check_output([dotnet,'--version']).strip()==b'10.0.405'
 pins=[digest(f)for f in(exe,dur,ref)];common=[dotnet,csc,'-nologo','-noconfig','-nostdlib+','-warnaserror+','-nullable:enable',*['-reference:'+str(f)for f in refs]]
 config=json.dumps({'runtimeOptions':{'tfm':'net10.0','framework':{'name':'Microsoft.NETCore.App','version':'10.0.16'}}})
 counts=collections.Counter();rng=random.Random(72117);edges=[MIN,MIN+1,-9007199254740993,-64,-1,0,1,7,63,64,9007199254740993,MAX]+[rng.randint(MIN,MAX)for _ in range(7)];rows=[(n,t)for n in ('f','precedence','test')for t in itertools.product(edges,repeat=2)]+[('consts',()),('main',())]
 with tempfile.TemporaryDirectory()as td:
  root=Path(td)
  def call(b,*args,reject=False):
   p=subprocess.run([b,'typed',*args],cwd=root,capture_output=True,timeout=60)
   if reject:assert p.returncode and not p.stdout and p.stderr,(args,p.returncode,p.stdout,p.stderr)
   else:assert p.returncode==0 and not p.stderr,(args,p.returncode,p.stdout,p.stderr)
   return p.stdout
  def compile_run(source,driver,out,opts='+',data='',reject=False):
   out.with_suffix('.runtimeconfig.json').write_text(config)
   p=subprocess.run([*common,'-target:exe','-main:Driver','-checked-','-optimize'+opts,'-out:'+str(out),source,driver],capture_output=True,timeout=60)
   if reject:assert p.returncode and not out.exists();return p.stdout+p.stderr
   assert not p.returncode,(p.stdout,p.stderr)
   p=subprocess.run([dotnet,out],input=data,text=True,capture_output=True,timeout=60);assert not p.returncode and not p.stderr,(p.stdout[:200],p.stderr)
   return p.stdout
  expected,_=exact_capability_append(call(ref,'capabilities'),None,allow_guarded_dynamic_range_delta=allow_guarded_dynamic_range_delta,allow_csharp_import_delta=not reference_supports_csharp_import,allow_local_scalar_loans_delta=allow_local_scalar_loans_delta,allow_swift_import_delta=allow_swift_import_delta,allow_local_shared_reborrows_delta=allow_local_shared_reborrows_delta,allow_zig_import_delta=allow_zig_import_delta,allow_scoped_scalar_loans_delta=allow_scoped_scalar_loans_delta,allow_cpp_import_delta=allow_cpp_import_delta,allow_project_dependency_intent_delta=allow_project_dependency_intent_delta,allow_terminal_branch_loans_delta=allow_terminal_branch_loans_delta,allow_wat_import_delta=allow_wat_import_delta,allow_project_dependency_activation_delta=allow_project_dependency_activation_delta,allow_project_source_import_rust_delta=allow_project_source_import_rust_delta,allow_project_dependency_resolution_delta=allow_project_dependency_resolution_delta,allow_project_source_import_c_delta=allow_project_source_import_c_delta,allow_project_dependency_graph_resolution_delta=allow_project_dependency_graph_resolution_delta,allow_project_python_delta=allow_project_python_delta,allow_project_dependency_graph_lock_delta=allow_project_dependency_graph_lock_delta,allow_project_python_trinity_delta=allow_project_python_trinity_delta,allow_package_metadata_delta=allow_package_metadata_delta,allow_python_project_source_import_delta=allow_python_project_source_import_delta,allow_registry_metadata_delta=allow_registry_metadata_delta,allow_project_javascript_delta=allow_project_javascript_delta,allow_project_typescript_delta=allow_project_typescript_delta,allow_typescript_project_source_import_delta=allow_typescript_project_source_import_delta,allow_multi_static_traits_delta=allow_multi_static_traits_delta,allow_javascript_project_source_import_delta=allow_javascript_project_source_import_delta,allow_static_trait_defaults_delta=allow_static_trait_defaults_delta,allow_generic_static_trait_delta=allow_generic_static_trait_delta,allow_project_cpp_delta=allow_project_cpp_delta,allow_project_cpp_trinity_delta=allow_project_cpp_trinity_delta,allow_generic_receiver_chains_delta=allow_generic_receiver_chains_delta,allow_cpp_project_source_import_delta=allow_cpp_project_source_import_delta,allow_nonterminal_branch_loans_delta=allow_nonterminal_branch_loans_delta,allow_project_kotlin_delta=allow_project_kotlin_delta,allow_shadowed_scalar_loans_delta=allow_shadowed_scalar_loans_delta);assert call(exe,'capabilities')==call(dur,'capabilities')==expected
  for mut in (False,True):
   wd=root/str(mut);wd.mkdir();f=wd/'Original.cs';f.write_text(SOURCE.replace('a^19L','a^23L')if mut else SOURCE);before=snap(wd);out=wd/'imported.dur'
   if reference_supports_csharp_import:prior=call(ref,'import-source',f,'--from','csharp')
   else:call(ref,'import-source',f,'--from','csharp','--out',out,reject=True);counts['prior_refused']+=1
   assert snap(wd)==before
   source=call(exe,'import-source',f,'--from','csharp');assert call(dur,'import-source',f,'--from','cs')==call(exe,'import-source',f,'--from','cs')==source
   if reference_supports_csharp_import:assert source==prior;counts['prior_source_exact']+=1
   out.write_bytes(source);wire=wd/'source.durir';wire.write_bytes(call(exe,'ir',out));assert call(dur,'ir',out)==wire.read_bytes()==call(exe,'ir',wire)
   if reference_supports_csharp_import:assert call(ref,'ir',out)==wire.read_bytes();counts['prior_wire_exact']+=1
   recovered=wd/'recovered.dur';recovered.write_bytes(call(exe,'recover',wire));assert a.structural(call(exe,'ir',recovered))==a.structural(wire.read_bytes())
   want=[oracle(n,p,mut)for n,p in rows]
   def check(k,v):
    assert len(v)==len(want)and all(a.same(x,y)for x,y in zip(v,want)),(k,[(x,y)for x,y in zip(v,want)if not a.same(x,y)][:5]);counts[('mutant_'if mut else 'original_')+k]+=len(v)
    if mut:counts['expected_changes']+=sum(oracle(n,p,False)!=w for(n,p),w in zip(rows,want))
   for b,p in ((exe,out),(exe,wire),(exe,recovered),(dur,wire)):check('vm',[a.value(a.vm(b,p,a.Case(n,args,w)))for (n,args),w in zip(rows,want)])
   g=wd/'Generated.cs';g.write_bytes(call(exe,'convert',wire,'--to','csharp'))
   for generated,path in ((False,f),(True,g)):
    driver=wd/'Driver.cs';prefix='DurProgram.dur_fn_'if generated else 'ScalarProgram.'
    body='using System;public static class Driver{static void Print(long n){Console.WriteLine(n);}static void Print(bool b){Console.WriteLine(b?"true":"false");}public static int Main(){string? line;while((line=Console.ReadLine())!=null){var r=line.Split(\' \');switch(r[0]){'
    for name in ('f','precedence','test','consts','main'):
     args='long.Parse(r[1]),long.Parse(r[2])'if name in ('f','precedence','test')else ''
     body+=f'case "{name}":Print({prefix}{name}({args}));break;'
    body+='default:return 2;}}return 0;}}'
    driver.write_text(body);data=''.join(' '.join([n,*map(str,aa)])+'\n'for n,aa in rows)
    for opt in ('+','-'):
     raw=compile_run(path,driver,wd/(('generated'if generated else 'original')+opt+'.dll'),opt,data);counts['native_compiles']+=1
     check('native_generated_csharp'if generated else 'native_original_csharp',[x=='true'if x in ('true','false')else int(x)for x in raw.splitlines()])
   for args in (('import-source',g,'--from','csharp'),('import',g,'--from','csharp','--ir',wire)):
    before=snap(wd);call(exe,*args,'--out',wd/'absent.dur',reject=True);assert snap(wd)==before;counts['no_metadata_or_wrapper_import']+=1
  collision=root/'Collision.cs';collision.write_text('public static class ScalarProgram { public static long ScalarProgram(){return 42L;} }')
  driver=root/'NativeControl.cs';driver.write_text('public static class Driver { public static int Main(){return 0;} }')
  msg=compile_run(collision,driver,root/'bad.dll',reject=True);assert b'CS0542' in msg,msg
  before=snap(root)
  for b in (exe,dur):call(b,'import-source',collision,'--from','csharp','--out',root/'absent.dur',reject=True);assert snap(root)==before;counts['actual_native_invalid_class_member_refused_no_write']+=1
  wrap=root/'Wrap.cs';wrap.write_text('public static class ScalarProgram {public static long f(long x){return x+1L;}public static long main(){return 42L;}}')
  driver.write_text('using System;public static class Driver{public static int Main(){Console.WriteLine(ScalarProgram.f(long.MaxValue));return 0;}}')
  raw=compile_run(wrap,driver,root/'wrap.dll');assert raw.strip()==str(MIN)
  before=snap(root)
  for b in (exe,dur):call(b,'import-source',wrap,'--from','csharp','--out',root/'absent.dur',reject=True);assert snap(root)==before;counts['actual_native_unchecked_wrap_refused_no_write']+=1
  bad=['public static class ScalarProgram { public static long f(long x){return x<<1;} }','public static class ScalarProgram {public static long f(int x){return 42L;}}','public static class ScalarProgram {public static long f(long? x){return 42L;}}','public static class ScalarProgram {public static long f(long x){x=1L;return x;}}','public static class ScalarProgram {public static long f(long x){var y=x;return y;}}','namespace X{public static class ScalarProgram {public static long main(){return 42L;}}}','public static class ScalarProgram {public static long main(){return 9223372036854775807L+1L;}}']
  for i,s in enumerate(bad):
   f=root/f'bad{i}.cs';f.write_text(s);before=snap(root)
   for b in (exe,dur):call(b,'import-source',f,'--from','csharp','--out',root/'absent.dur',reject=True);assert snap(root)==before;counts['unsupported_no_write']+=1
 assert [digest(f)for f in(exe,dur,ref)]==pins and all(digest(f)==h for f,h in toolpins.items())
 return dict(candidate_sha256=pins[0],dur_sha256=pins[1],reference_sha256=pins[2],tool_sha256={f.name:h for f,h in toolpins.items()},sdk='10.0.405',runtime='10.0.16',counts=dict(counts),proof=False,unexpected=0)
if __name__=='__main__':
 p=argparse.ArgumentParser()
 for n in ('dur','genesis','reference','dotnet','archive','report'):p.add_argument('--'+n,type=Path,required=True)
 p.add_argument('--allow-guarded-dynamic-range-delta',action='store_true');p.add_argument('--allow-local-scalar-loans-delta',action='store_true');p.add_argument('--allow-swift-import-delta',action='store_true');p.add_argument('--allow-local-shared-reborrows-delta',action='store_true');p.add_argument('--allow-zig-import-delta',action='store_true');p.add_argument('--allow-scoped-scalar-loans-delta',action='store_true');p.add_argument('--allow-cpp-import-delta',action='store_true');p.add_argument('--allow-project-dependency-intent-delta',action='store_true');p.add_argument('--allow-terminal-branch-loans-delta',action='store_true');p.add_argument('--allow-wat-import-delta',action='store_true');p.add_argument('--allow-project-dependency-activation-delta',action='store_true');p.add_argument('--allow-project-source-import-rust-delta',action='store_true');p.add_argument('--allow-project-dependency-resolution-delta',action='store_true');p.add_argument('--reference-supports-csharp-import',action='store_true');p.add_argument('--allow-project-source-import-c-delta',action='store_true');p.add_argument('--allow-project-dependency-graph-resolution-delta',action='store_true');p.add_argument('--allow-project-python-delta',action='store_true');p.add_argument('--allow-project-dependency-graph-lock-delta',action='store_true');p.add_argument("--allow-project-python-trinity-delta",action="store_true");p.add_argument("--allow-package-metadata-delta",action="store_true");p.add_argument("--allow-python-project-source-import-delta",action="store_true");p.add_argument("--allow-registry-metadata-delta",action="store_true");p.add_argument("--allow-project-javascript-delta",action="store_true");p.add_argument("--allow-project-typescript-delta",action="store_true");p.add_argument("--allow-typescript-project-source-import-delta",action="store_true");p.add_argument("--allow-multi-static-traits-delta",action="store_true");p.add_argument("--allow-javascript-project-source-import-delta",action="store_true");p.add_argument("--allow-static-trait-defaults-delta",action="store_true");p.add_argument("--allow-generic-static-trait-delta",action="store_true");p.add_argument("--allow-project-cpp-delta",action="store_true");p.add_argument("--allow-project-cpp-trinity-delta",action="store_true");p.add_argument("--allow-generic-receiver-chains-delta",action="store_true");p.add_argument("--allow-cpp-project-source-import-delta",action="store_true");p.add_argument("--allow-nonterminal-branch-loans-delta",action="store_true");p.add_argument("--allow-project-kotlin-delta",action="store_true");p.add_argument("--allow-shadowed-scalar-loans-delta",action="store_true");u=p.parse_args();u.report.write_text(json.dumps(qualify(u.genesis.resolve(),u.dur.resolve(),u.reference.resolve(),u.dotnet.resolve(),u.archive.resolve(),u.allow_guarded_dynamic_range_delta,u.reference_supports_csharp_import,u.allow_local_scalar_loans_delta,u.allow_swift_import_delta,u.allow_local_shared_reborrows_delta,u.allow_zig_import_delta,u.allow_scoped_scalar_loans_delta,u.allow_cpp_import_delta,u.allow_project_dependency_intent_delta,u.allow_terminal_branch_loans_delta,u.allow_wat_import_delta,u.allow_project_dependency_activation_delta,u.allow_project_source_import_rust_delta,u.allow_project_dependency_resolution_delta,u.allow_project_source_import_c_delta,u.allow_project_dependency_graph_resolution_delta,u.allow_project_python_delta,u.allow_project_dependency_graph_lock_delta,allow_project_python_trinity_delta=u.allow_project_python_trinity_delta,allow_package_metadata_delta=u.allow_package_metadata_delta,allow_python_project_source_import_delta=u.allow_python_project_source_import_delta,allow_registry_metadata_delta=u.allow_registry_metadata_delta,allow_project_javascript_delta=u.allow_project_javascript_delta,allow_project_typescript_delta=u.allow_project_typescript_delta,allow_typescript_project_source_import_delta=u.allow_typescript_project_source_import_delta,allow_multi_static_traits_delta=u.allow_multi_static_traits_delta,allow_javascript_project_source_import_delta=u.allow_javascript_project_source_import_delta,allow_static_trait_defaults_delta=u.allow_static_trait_defaults_delta,allow_generic_static_trait_delta=u.allow_generic_static_trait_delta,allow_project_cpp_delta=u.allow_project_cpp_delta,allow_project_cpp_trinity_delta=u.allow_project_cpp_trinity_delta,allow_generic_receiver_chains_delta=u.allow_generic_receiver_chains_delta,allow_cpp_project_source_import_delta=u.allow_cpp_project_source_import_delta,allow_nonterminal_branch_loans_delta=u.allow_nonterminal_branch_loans_delta,allow_project_kotlin_delta=u.allow_project_kotlin_delta,allow_shadowed_scalar_loans_delta=u.allow_shadowed_scalar_loans_delta),indent=2)+'\n')
