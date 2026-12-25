#!/usr/bin/env python3
"""Independent checked pure compile-time folding and unchanged runtime source profile."""
import argparse,collections,hashlib,itertools,json,random,tempfile,subprocess,sys
from pathlib import Path
import acceptance32 as a
from acceptance46_registry import snap
from acceptance53_js_independent import exact_capability_append
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import trinity_ir8 as tr
MIN=-(1<<63);MAX=(1<<63)-1
PREFIX='pure int calc(int a,int b){return a^b;} pure bool bad(){return 1/0==0;} '
def digest(f):return hashlib.sha256(f.read_bytes()).hexdigest()
def qualify(exe,dur,ref,cc,rustc,go,skip_native=False,allow_project_go_delta=False,reference_supports_comptime=False,allow_local_standard_sums_delta=False,allow_go_trinity_delta=False,allow_lexical_blocks_delta=False,allow_project_source_import_delta=False,allow_checked_array_get_delta=False,allow_kotlin_import_delta=False,allow_guarded_dynamic_range_delta=False,allow_csharp_import_delta=False,allow_local_scalar_loans_delta=False,allow_swift_import_delta=False,allow_local_shared_reborrows_delta=False,allow_zig_import_delta=False,allow_scoped_scalar_loans_delta=False,allow_cpp_import_delta=False,allow_project_dependency_intent_delta=False,allow_terminal_branch_loans_delta=False,allow_wat_import_delta=False,allow_project_dependency_activation_delta=False,allow_project_source_import_rust_delta=False,allow_project_dependency_resolution_delta=False):
 counts=collections.Counter();rng=random.Random(68093);pins=[digest(x)for x in(exe,dur,ref)];tr.BOOL_FNS=set()
 pairs=[(MIN,0),(MIN,MAX),(MAX,0),(MAX,MAX),(-1,0),(0,0),(0,1),(40,3),(41,3),(MAX,-1),(-9007199254740993,7),(9007199254740993,7)]+[(rng.randint(MIN,MAX),rng.randint(MIN,MAX))for _ in range(12)]
 with tempfile.TemporaryDirectory()as td:
  root=Path(td)
  def call(b,*args,reject=False,typed=True):
   p=subprocess.run([b,*(['typed']if typed else []),*args],cwd=root,capture_output=True,timeout=60)
   if reject:assert p.returncode!=0 and not p.stdout and p.stderr,(args,p.returncode,p.stdout,p.stderr)
   else:assert p.returncode==0 and not p.stderr,(args,p.returncode,p.stdout,p.stderr)
   return p.stdout
  expected,_=exact_capability_append(call(ref,'capabilities'),None,allow_comptime_calls_delta=not reference_supports_comptime,allow_project_go_delta=allow_project_go_delta,allow_local_standard_sums_delta=allow_local_standard_sums_delta,allow_go_trinity_delta=allow_go_trinity_delta,allow_lexical_blocks_delta=allow_lexical_blocks_delta,allow_project_source_import_delta=allow_project_source_import_delta,allow_checked_array_get_delta=allow_checked_array_get_delta,allow_kotlin_import_delta=allow_kotlin_import_delta,allow_guarded_dynamic_range_delta=allow_guarded_dynamic_range_delta,allow_csharp_import_delta=allow_csharp_import_delta,allow_local_scalar_loans_delta=allow_local_scalar_loans_delta,allow_swift_import_delta=allow_swift_import_delta,allow_local_shared_reborrows_delta=allow_local_shared_reborrows_delta,allow_zig_import_delta=allow_zig_import_delta,allow_scoped_scalar_loans_delta=allow_scoped_scalar_loans_delta,allow_cpp_import_delta=allow_cpp_import_delta,allow_project_dependency_intent_delta=allow_project_dependency_intent_delta,allow_terminal_branch_loans_delta=allow_terminal_branch_loans_delta,allow_wat_import_delta=allow_wat_import_delta,allow_project_dependency_activation_delta=allow_project_dependency_activation_delta,allow_project_source_import_rust_delta=allow_project_source_import_rust_delta,allow_project_dependency_resolution_delta=allow_project_dependency_resolution_delta);assert call(exe,'capabilities')==call(dur,'capabilities')==expected
  old=root/'const.dur';old.write_text('int main(){const int x=20+22;return x;}')
  for args in (('ir',old),('run',old),*(('convert',old,'--to',x)for x in json.loads(call(ref,'capabilities'))['export'])):assert call(exe,*args)==call(ref,*args);counts['prior_const_exact']+=1
  for i,(x,y)in enumerate(pairs):
   wd=root/str(i);wd.mkdir();source=wd/'source.dur';source.write_text(PREFIX+f'int main(){{comptime int a=calc({x},{y});comptime int b=calc(a,7);comptime bool ok=false&&bad();if(ok){{return 0;}}else{{return b;}}}}');want=(x^y)^7;before=snap(wd);no=wd/'absent.durir';
   if reference_supports_comptime:prior_wire=call(ref,'ir',source);assert snap(wd)==before
   else:call(ref,'ir',source,'--out',no,reject=True);assert snap(wd)==before;counts['prior_comptime_refused']+=1
   for b in (exe,dur):call(b,'ir',source,'--out',no,reject=True,typed=False);assert snap(wd)==before;counts['legacy_comptime_refused']+=1
   wire=wd/'source.durir';wire.write_bytes(call(exe,'ir',source))
   if reference_supports_comptime:assert wire.read_bytes()==prior_wire;counts['prior_comptime_wire_exact']+=1
   assert call(dur,'ir',source)==wire.read_bytes()and call(exe,'ir',wire)==wire.read_bytes();recovered=wd/'recover.dur';recovered.write_bytes(call(exe,'recover',wire));assert a.structural(call(exe,'ir',recovered))==a.structural(wire.read_bytes())
   manual=wd/'manual.dur';manual.write_text(PREFIX+f'int main(){{int a={x^y};int b={want};bool ok=false;if(ok){{return 0;}}else{{return b;}}}}');manual_wire=call(ref,'ir',manual);assert a.structural(manual_wire)==a.structural(wire.read_bytes()),(i,manual_wire,wire.read_bytes());counts['manual_folded_ir_exact_ignoring_spans']+=1
   assert sum(l.startswith(b'fn ')for l in wire.read_bytes().splitlines())==3;counts['no_generated_evaluator']+=1
   for b,f in ((exe,source),(exe,wire),(exe,recovered),(dur,wire)):
    r=a.vm(b,f,a.Case('main',(),want),trace=128);assert a.value(r)==want and not r['trace_truncated'] and all(e['function']=='main'for e in r['trace']);counts['folded_vm']+=1;counts['no_runtime_initializer_trace']+=1
   if not skip_native and i in (0,7,8):
    for target in ('c','rust','go','python'):
     assert tr.native_results(exe,wire,[tr.Case('main',(),want)],target,cc,rustc,go)==[want];counts['native_'+target]+=1
  bad=['pure int f(int x){return 1/x;}int main(){comptime int a=f(0);return 42;}','pure int f(int x){return x+1;}int main(){comptime int a=f(9223372036854775807);return 42;}','pure int f(int x){return 1<<x;}int main(){comptime int a=f(64);return 42;}','int helper(int n){comptime int x=n;return x;} int main(){return helper(1);}','int main(){int n=42;comptime int x=n;return x;}','int main(){comptime int x=y;comptime int y=42;return x;}','int hidden(){return 42;}int main(){comptime int x=hidden();return x;}','pure bool bad(){return 1/0==0;}int main(){comptime bool ok=true&&bad();return 42;}','int main(){comptime bool a=42;return 0;}','int main(){comptime int x=true;return x;}','int main(){if(true){comptime int a=1;return a;}else{return 0;}}','int unused(){comptime int x=1/0;return x;}int main(){return 42;}','int main(){'+''.join('comptime int x'+str(i)+'=1;'for i in range(9))+'return 42;}']
  for i,s in enumerate(bad):
   f=root/f'bad{i}.dur';f.write_text(s);before=snap(root)
   for b in (exe,dur):call(b,'ir',f,'--out',root/'no.durir',reject=True);assert snap(root)==before;counts['invalid_no_write']+=1
 assert [digest(x)for x in(exe,dur,ref)]==pins
 return dict(candidate_sha256=pins[0],dur_sha256=pins[1],reference_sha256=pins[2],counts=dict(counts),proof=False,unexpected=0)
if __name__=='__main__':
 p=argparse.ArgumentParser()
 for n in ('dur','genesis','reference','rustc','go','report'):p.add_argument('--'+n,type=Path,required=True)
 p.add_argument('--cc',default='cc');p.add_argument('--skip-native',action='store_true');p.add_argument('--allow-project-go-delta',action='store_true');p.add_argument('--reference-supports-comptime',action='store_true');p.add_argument('--allow-local-standard-sums-delta',action='store_true');p.add_argument('--allow-go-trinity-delta',action='store_true');p.add_argument('--allow-lexical-blocks-delta',action='store_true');p.add_argument('--allow-project-source-import-delta',action='store_true');p.add_argument('--allow-checked-array-get-delta',action='store_true');p.add_argument('--allow-kotlin-import-delta',action='store_true');p.add_argument('--allow-guarded-dynamic-range-delta',action='store_true');p.add_argument('--allow-csharp-import-delta',action='store_true');p.add_argument('--allow-local-scalar-loans-delta',action='store_true');p.add_argument('--allow-swift-import-delta',action='store_true');p.add_argument('--allow-local-shared-reborrows-delta',action='store_true');p.add_argument('--allow-zig-import-delta',action='store_true');p.add_argument('--allow-scoped-scalar-loans-delta',action='store_true');p.add_argument('--allow-cpp-import-delta',action='store_true');p.add_argument('--allow-project-dependency-intent-delta',action='store_true');p.add_argument('--allow-terminal-branch-loans-delta',action='store_true');p.add_argument('--allow-wat-import-delta',action='store_true');p.add_argument('--allow-project-dependency-activation-delta',action='store_true');p.add_argument('--allow-project-source-import-rust-delta',action='store_true');p.add_argument('--allow-project-dependency-resolution-delta',action='store_true');u=p.parse_args();u.report.write_text(json.dumps(qualify(u.genesis.resolve(),u.dur.resolve(),u.reference.resolve(),u.cc,u.rustc.resolve(),u.go.resolve(),u.skip_native,u.allow_project_go_delta,u.reference_supports_comptime,u.allow_local_standard_sums_delta,u.allow_go_trinity_delta,u.allow_lexical_blocks_delta,u.allow_project_source_import_delta,u.allow_checked_array_get_delta,u.allow_kotlin_import_delta,u.allow_guarded_dynamic_range_delta,u.allow_csharp_import_delta,u.allow_local_scalar_loans_delta,u.allow_swift_import_delta,u.allow_local_shared_reborrows_delta,u.allow_zig_import_delta,u.allow_scoped_scalar_loans_delta,u.allow_cpp_import_delta,u.allow_project_dependency_intent_delta,u.allow_terminal_branch_loans_delta,u.allow_wat_import_delta,u.allow_project_dependency_activation_delta,u.allow_project_source_import_rust_delta,u.allow_project_dependency_resolution_delta),indent=2)+'\n')
