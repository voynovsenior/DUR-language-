#!/usr/bin/env python3
"""Independent constrained Zig source import; actual Debug/ReleaseSafe native finite verification."""
import argparse,collections,hashlib,itertools,json,os,random,resource,subprocess,tempfile
from pathlib import Path
import acceptance32 as a
from acceptance46_registry import snap
from acceptance53_js_independent import exact_capability_append
MIN=-(1<<63);MAX=(1<<63)-1
SOURCE="""pub fn f(a: i64, b: i64) i64 { var x: i64 = a ^ @as(i64,19); if (b < @as(i64,0)) { x &= b; } else { x |= b; } return x ^ @as(i64,7); }
pub fn precedence(a: i64, b: i64) i64 { return a | b & @as(i64,7) ^ @as(i64,3); }
pub fn compare(a: i64, b: i64) bool { return (a ^ b) > @as(i64,0) or a == b; }
pub fn consts() i64 { const x: i64 = -@as(i64,9223372036854775807) - @as(i64,1); return x; }
pub fn divs() i64 { const q: i64 = @divTrunc(-@as(i64,7), @as(i64,3)); const r: i64 = @rem(-@as(i64,7), @as(i64,3)); return q ^ r; }
pub fn main() i64 { return f(@as(i64,42), @as(i64,0)); }
"""
HEADER='const d = @import("module.zig");\nconst std = @import("std");\nfn report(v: anytype) !void { const w = std.io.getStdOut().writer(); if (@TypeOf(v) == bool) { try w.print("{s}\\n", .{if(v) "true" else "false"}); } else { comptime { if(@TypeOf(v) != i64) @compileError("wrong return type"); } try w.print("{d}\\n", .{v}); } }\n'
def oracle(n,aa,mut):
 if n=='f':
  a,b=aa;x=a^(23 if mut else 19);return (x&b if b<0 else x|b)^7
 if n=='precedence':a,b=aa;return ((a|b)&7)^3
 if n=='compare':a,b=aa;return (a^b)>0 or a==b
 if n=='consts':return MIN
 if n=='divs':return 1
 if n=='main':return (42^(23 if mut else 19))^7
 raise AssertionError(n)
def digest(f):
 with f.open('rb')as raw:return hashlib.file_digest(raw,'sha256').hexdigest()
def qualify(exe,dur,ref,zig,archive,allow_local_shared_reborrows_delta=False,reference_supports_zig_import=False,allow_scoped_scalar_loans_delta=False,allow_cpp_import_delta=False,allow_project_dependency_intent_delta=False,allow_terminal_branch_loans_delta=False,allow_wat_import_delta=False,allow_project_dependency_activation_delta=False,allow_project_source_import_rust_delta=False,allow_project_dependency_resolution_delta=False,allow_project_source_import_c_delta=False,allow_project_dependency_graph_resolution_delta=False,allow_project_python_delta=False,allow_project_dependency_graph_lock_delta=False,allow_project_python_trinity_delta=False,allow_package_metadata_delta=False,allow_python_project_source_import_delta=False,allow_registry_metadata_delta=False,allow_project_javascript_delta=False,allow_project_typescript_delta=False,allow_typescript_project_source_import_delta=False,allow_multi_static_traits_delta=False,allow_javascript_project_source_import_delta=False,allow_static_trait_defaults_delta=False,allow_generic_static_trait_delta=False,allow_project_cpp_delta=False,allow_project_cpp_trinity_delta=False,allow_generic_receiver_chains_delta=False,allow_cpp_project_source_import_delta=False,allow_nonterminal_branch_loans_delta=False,allow_project_kotlin_delta=False,allow_shadowed_scalar_loans_delta=False):
 toolpins={archive:'24aeeec8af16c381934a6cd7d95c807a8cb2cf7df9fa40d359aa884195c4716c',zig:'9df4f1d2eaa7c6ee7649d0e13853ad40deed5d94e643e9ff2a2bab52ffd9feee',zig.parent/'lib/std/std.zig':'c6901551af28dd552c8fdf9c66e3ac3f7d6232ee834d473ca499ae24a9a5268c'}
 assert all(digest(f)==h for f,h in toolpins.items());assert subprocess.check_output([zig,'version']).strip()==b'0.14.1'
 pins=[digest(f)for f in(exe,dur,ref)];counts=collections.Counter();rng=random.Random(74117);edges=[MIN,MIN+1,-9007199254740993,-64,-1,0,1,7,63,64,9007199254740993,MAX]+[rng.randint(MIN,MAX)for _ in range(7)];pairs=list(itertools.product(edges,repeat=2));rows=[(n,t)for n in ('f','precedence','compare')for t in pairs]+[('consts',()),('divs',()),('main',())]
 with tempfile.TemporaryDirectory()as td:
  root=Path(td);common=[zig,'build-exe','--cache-dir',root/'cache','--global-cache-dir',root/'global']
  def call(b,*args,reject=False):
   p=subprocess.run([b,'typed',*args],cwd=root,capture_output=True,timeout=60)
   if reject:assert p.returncode and not p.stdout and p.stderr,(args,p.returncode,p.stdout,p.stderr)
   else:assert p.returncode==0 and not p.stderr,(args,p.returncode,p.stdout,p.stderr)
   return p.stdout
  def compile_zig(driver,out,opt='Debug',reject=False):
   p=subprocess.run([*common,driver,'-O',opt,'-femit-bin='+str(out)],capture_output=True,timeout=120,cwd=driver.parent)
   if reject:assert p.returncode and not out.exists();return p.stdout+p.stderr
   assert not p.returncode,(p.stdout,p.stderr)
  expected,_=exact_capability_append(call(ref,'capabilities'),None,allow_local_shared_reborrows_delta=allow_local_shared_reborrows_delta,allow_zig_import_delta=not reference_supports_zig_import,allow_scoped_scalar_loans_delta=allow_scoped_scalar_loans_delta,allow_cpp_import_delta=allow_cpp_import_delta,allow_project_dependency_intent_delta=allow_project_dependency_intent_delta,allow_terminal_branch_loans_delta=allow_terminal_branch_loans_delta,allow_wat_import_delta=allow_wat_import_delta,allow_project_dependency_activation_delta=allow_project_dependency_activation_delta,allow_project_source_import_rust_delta=allow_project_source_import_rust_delta,allow_project_dependency_resolution_delta=allow_project_dependency_resolution_delta,allow_project_source_import_c_delta=allow_project_source_import_c_delta,allow_project_dependency_graph_resolution_delta=allow_project_dependency_graph_resolution_delta,allow_project_python_delta=allow_project_python_delta,allow_project_dependency_graph_lock_delta=allow_project_dependency_graph_lock_delta,allow_project_python_trinity_delta=allow_project_python_trinity_delta,allow_package_metadata_delta=allow_package_metadata_delta,allow_python_project_source_import_delta=allow_python_project_source_import_delta,allow_registry_metadata_delta=allow_registry_metadata_delta,allow_project_javascript_delta=allow_project_javascript_delta,allow_project_typescript_delta=allow_project_typescript_delta,allow_typescript_project_source_import_delta=allow_typescript_project_source_import_delta,allow_multi_static_traits_delta=allow_multi_static_traits_delta,allow_javascript_project_source_import_delta=allow_javascript_project_source_import_delta,allow_static_trait_defaults_delta=allow_static_trait_defaults_delta,allow_generic_static_trait_delta=allow_generic_static_trait_delta,allow_project_cpp_delta=allow_project_cpp_delta,allow_project_cpp_trinity_delta=allow_project_cpp_trinity_delta,allow_generic_receiver_chains_delta=allow_generic_receiver_chains_delta,allow_cpp_project_source_import_delta=allow_cpp_project_source_import_delta,allow_nonterminal_branch_loans_delta=allow_nonterminal_branch_loans_delta,allow_project_kotlin_delta=allow_project_kotlin_delta,allow_shadowed_scalar_loans_delta=allow_shadowed_scalar_loans_delta);assert call(exe,'capabilities')==call(dur,'capabilities')==expected
  for mut in (False,True):
   wd=root/str(mut);wd.mkdir();f=wd/'Original.zig';f.write_text(SOURCE.replace('a ^ @as(i64,19)','a ^ @as(i64,23)')if mut else SOURCE);before=snap(wd);out=wd/'imported.dur'
   if reference_supports_zig_import:prior=call(ref,'import-source',f,'--from','zig')
   else:call(ref,'import-source',f,'--from','zig','--out',out,reject=True);counts['prior_refused']+=1
   assert snap(wd)==before
   source=call(exe,'import-source',f,'--from','zig');assert call(dur,'import-source',f,'--from','zig')==source
   if reference_supports_zig_import:assert source==prior;counts['prior_source_exact']+=1
   out.write_bytes(source);wire=wd/'source.durir';wire.write_bytes(call(exe,'ir',out));assert call(dur,'ir',out)==wire.read_bytes()==call(exe,'ir',wire)
   if reference_supports_zig_import:assert call(ref,'ir',out)==wire.read_bytes();counts['prior_wire_exact']+=1
   recovered=wd/'recovered.dur';recovered.write_bytes(call(exe,'recover',wire));assert a.structural(call(exe,'ir',recovered))==a.structural(wire.read_bytes())
   want=[oracle(n,p,mut)for n,p in rows]
   def check(k,v):
    assert len(v)==len(want)and all(a.same(x,y)for x,y in zip(v,want)),(k,[(x,y)for x,y in zip(v,want)if not a.same(x,y)][:5]);counts[('mutant_'if mut else 'original_')+k]+=len(v)
    if mut:counts['expected_changes']+=sum(oracle(n,p,False)!=w for(n,p),w in zip(rows,want))
   for b,p in ((exe,out),(exe,wire),(exe,recovered),(dur,wire)):check('vm',[a.value(a.vm(b,p,a.Case(n,args,w)))for (n,args),w in zip(rows,want)])
   g=wd/'Generated.zig';g.write_bytes(call(exe,'convert',wire,'--to','zig'))
   for generated,path in ((False,f),(True,g)):
    nroot=wd/('generated'if generated else 'original');nroot.mkdir();(nroot/'module.zig').write_bytes(path.read_bytes());driver=nroot/'driver.zig';prefix='d.dur_fn_'if generated else 'd.'
    body=HEADER+'const pairs = [_][2]i64{'+','.join('.{'+str(x)+','+str(y)+'}'for x,y in pairs)+'};\npub fn main() !void {\n'
    for name in ('f','precedence','compare'):
     body+='for (pairs) |p| { try report('+('try 'if generated else '')+prefix+name+'(p[0],p[1])); }\n'
    for name in ('consts','divs','main'):
     body+='try report('+('try 'if generated else '')+prefix+name+'());\n'
    body+='}\n';driver.write_text(body)
    for opt in ('Debug','ReleaseSafe'):
     binary=nroot/opt;compile_zig(driver,binary,opt);counts['native_compiles']+=1
     p=subprocess.run([binary],text=True,capture_output=True,timeout=120);assert not p.returncode and not p.stderr,(p.stdout[:200],p.stderr)
     check(('native_generated_zig'if generated else 'native_original_zig')+opt,[x=='true'if x in ('true','false')else int(x)for x in p.stdout.splitlines()])
   for args in (('import-source',g,'--from','zig'),('import',g,'--from','zig','--ir',wire)):
    before=snap(wd);call(exe,*args,'--out',wd/'absent.dur',reject=True);assert snap(wd)==before;counts['no_metadata_or_wrapper_import']+=1
  invalid=[
   ('pub fn f(a: i64) i64 { return @as(i64,42); }','d.f(@as(i64,1))'),
   ('pub fn f(a: i64) i64 { var x: i64 = a; return x; }','d.f(@as(i64,1))'),
   ('pub fn f(a: i64, b: i64) i64 { return a / b; }','d.f(@as(i64,1),@as(i64,2))'),('pub fn test(a: i64) i64 { return a; }','d.test(@as(i64,1))')]
  for i,(s,expr) in enumerate(invalid):
   wd=root/f'Invalid{i}';wd.mkdir();f=wd/'module.zig';f.write_text(s);driver=wd/'driver.zig';driver.write_text(HEADER+'pub fn main() !void { try report('+expr+'); }\n');msg=compile_zig(driver,wd/'invalid',reject=True);assert b'error:'in msg,msg
   before=snap(wd)
   for b in (exe,dur):call(b,'import-source',f,'--from','zig','--out',wd/'absent.dur',reject=True);assert snap(wd)==before;counts['actual_native_invalid_refused_no_write']+=1
  for wrap in (False,True):
   wd=root/('Wrap'if wrap else 'Trap');wd.mkdir();f=wd/'module.zig';f.write_text('pub fn f(x: i64) i64 { return x '+('+%'if wrap else '+')+' @as(i64,1); }');driver=wd/'driver.zig';driver.write_text(HEADER+'pub fn main() !void { try report(d.f(@as(i64,9223372036854775807))); }\n');binary=wd/'control';compile_zig(driver,binary)
   def no_core():resource.setrlimit(resource.RLIMIT_CORE,(0,0))
   p=subprocess.run([binary],capture_output=True,timeout=30,preexec_fn=no_core)
   if wrap:assert not p.returncode and p.stdout.strip()==str(MIN).encode()
   else:assert p.returncode!=0 and not p.stdout,(p.returncode,p.stdout,p.stderr)
   before=snap(wd)
   for b in (exe,dur):call(b,'import-source',f,'--from','zig','--out',wd/'absent.dur',reject=True);assert snap(wd)==before;counts['actual_native_'+('wrapping'if wrap else 'dynamic_trap')+'_refused_no_write']+=1
  bad=['pub fn f(x: i64) i64 { return x << @as(i64,1); }','pub fn f(x: i32) i64 { return @as(i64,x); }','pub fn f(x: ?i64) i64 { return @as(i64,42); }','pub fn f(x: i64) i64 { const y = x; return y; }','const std = @import("std");\npub fn main() i64 { return @as(i64,42); }','pub fn main() i64 { return @as(i64,9223372036854775807) + @as(i64,1); }']
  for i,s in enumerate(bad):
   f=root/f'Bad{i}.zig';f.write_text(s);before=snap(root)
   for b in (exe,dur):call(b,'import-source',f,'--from','zig','--out',root/'absent.dur',reject=True);assert snap(root)==before;counts['unsupported_no_write']+=1
 assert [digest(f)for f in(exe,dur,ref)]==pins and all(digest(f)==h for f,h in toolpins.items())
 return dict(candidate_sha256=pins[0],dur_sha256=pins[1],reference_sha256=pins[2],tool_sha256={f.name:h for f,h in toolpins.items()},zig_version='0.14.1',counts=dict(counts),proof=False,unexpected=0)
if __name__=='__main__':
 p=argparse.ArgumentParser()
 for n in ('dur','genesis','reference','zig','archive','report'):p.add_argument('--'+n,type=Path,required=True)
 p.add_argument('--allow-local-shared-reborrows-delta',action='store_true');p.add_argument('--allow-scoped-scalar-loans-delta',action='store_true');p.add_argument('--allow-cpp-import-delta',action='store_true');p.add_argument('--allow-project-dependency-intent-delta',action='store_true');p.add_argument('--allow-terminal-branch-loans-delta',action='store_true');p.add_argument('--allow-wat-import-delta',action='store_true');p.add_argument('--allow-project-dependency-activation-delta',action='store_true');p.add_argument('--allow-project-source-import-rust-delta',action='store_true');p.add_argument('--allow-project-dependency-resolution-delta',action='store_true');p.add_argument('--reference-supports-zig-import',action='store_true');p.add_argument('--allow-project-source-import-c-delta',action='store_true');p.add_argument('--allow-project-dependency-graph-resolution-delta',action='store_true');p.add_argument('--allow-project-python-delta',action='store_true');p.add_argument('--allow-project-dependency-graph-lock-delta',action='store_true');p.add_argument("--allow-project-python-trinity-delta",action="store_true");p.add_argument("--allow-package-metadata-delta",action="store_true");p.add_argument("--allow-python-project-source-import-delta",action="store_true");p.add_argument("--allow-registry-metadata-delta",action="store_true");p.add_argument("--allow-project-javascript-delta",action="store_true");p.add_argument("--allow-project-typescript-delta",action="store_true");p.add_argument("--allow-typescript-project-source-import-delta",action="store_true");p.add_argument("--allow-multi-static-traits-delta",action="store_true");p.add_argument("--allow-javascript-project-source-import-delta",action="store_true");p.add_argument("--allow-static-trait-defaults-delta",action="store_true");p.add_argument("--allow-generic-static-trait-delta",action="store_true");p.add_argument("--allow-project-cpp-delta",action="store_true");p.add_argument("--allow-project-cpp-trinity-delta",action="store_true");p.add_argument("--allow-generic-receiver-chains-delta",action="store_true");p.add_argument("--allow-cpp-project-source-import-delta",action="store_true");p.add_argument("--allow-nonterminal-branch-loans-delta",action="store_true");p.add_argument("--allow-project-kotlin-delta",action="store_true");p.add_argument("--allow-shadowed-scalar-loans-delta",action="store_true");u=p.parse_args();u.report.write_text(json.dumps(qualify(u.genesis.resolve(),u.dur.resolve(),u.reference.resolve(),u.zig.resolve(),u.archive.resolve(),u.allow_local_shared_reborrows_delta,u.reference_supports_zig_import,u.allow_scoped_scalar_loans_delta,u.allow_cpp_import_delta,u.allow_project_dependency_intent_delta,u.allow_terminal_branch_loans_delta,u.allow_wat_import_delta,u.allow_project_dependency_activation_delta,u.allow_project_source_import_rust_delta,u.allow_project_dependency_resolution_delta,u.allow_project_source_import_c_delta,u.allow_project_dependency_graph_resolution_delta,u.allow_project_python_delta,u.allow_project_dependency_graph_lock_delta,allow_project_python_trinity_delta=u.allow_project_python_trinity_delta,allow_package_metadata_delta=u.allow_package_metadata_delta,allow_python_project_source_import_delta=u.allow_python_project_source_import_delta,allow_registry_metadata_delta=u.allow_registry_metadata_delta,allow_project_javascript_delta=u.allow_project_javascript_delta,allow_project_typescript_delta=u.allow_project_typescript_delta,allow_typescript_project_source_import_delta=u.allow_typescript_project_source_import_delta,allow_multi_static_traits_delta=u.allow_multi_static_traits_delta,allow_javascript_project_source_import_delta=u.allow_javascript_project_source_import_delta,allow_static_trait_defaults_delta=u.allow_static_trait_defaults_delta,allow_generic_static_trait_delta=u.allow_generic_static_trait_delta,allow_project_cpp_delta=u.allow_project_cpp_delta,allow_project_cpp_trinity_delta=u.allow_project_cpp_trinity_delta,allow_generic_receiver_chains_delta=u.allow_generic_receiver_chains_delta,allow_cpp_project_source_import_delta=u.allow_cpp_project_source_import_delta,allow_nonterminal_branch_loans_delta=u.allow_nonterminal_branch_loans_delta,allow_project_kotlin_delta=u.allow_project_kotlin_delta,allow_shadowed_scalar_loans_delta=u.allow_shadowed_scalar_loans_delta),indent=2)+'\n')
