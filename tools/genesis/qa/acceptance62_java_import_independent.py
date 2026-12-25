#!/usr/bin/env python3
"""Independent Java primitive source-import differential on real JVM, not proof."""
import argparse,collections,itertools,json,random,tempfile,subprocess
from pathlib import Path
import acceptance32 as a
from acceptance34 import checked_invoke
from acceptance46_registry import snap
from acceptance53_js_independent import exact_capability_append
from acceptance61_js_import_independent import oracle,MIN,MAX
SOURCE='''public final class Original {
public static long mix(long n,long mask) { return (n & mask) ^ (~mask | n); }
public static boolean predicate(boolean p,boolean q,long n,long m) { return p && (n <= m || !q) || q && n != m; }
public static long update(boolean flag,long n) { long x=n; x ^= 31L; if(flag){x &= -8L;}else{x |= 16L;} x ^= -1L; return x; }
public static long exact() { final long x=-27L; final long y=5L; return (x/y)*7L+x%y; }
public static long main() {return 42L;}
}'''
def atom(x):return str(x).lower() if type(x)is bool else ('Long.MIN_VALUE' if x==MIN else str(x)+'L')
def qualify(dur,exe,ref,java,trait=False,reference_supports_java_import=False,allow_two_trait_methods_delta=False,new_export=None,allow_parallel_jobs_delta=False,allow_ts_import_delta=False,allow_task_flow_delta=False,allow_project_morph_delta=False,allow_async_source_delta=False,allow_project_morph_verify_delta=False,allow_scalar_match_delta=False,allow_project_trinity_delta=False,allow_comptime_calls_delta=False,allow_project_go_delta=False,allow_local_standard_sums_delta=False,allow_go_trinity_delta=False,allow_lexical_blocks_delta=False,allow_project_source_import_delta=False,allow_checked_array_get_delta=False,allow_kotlin_import_delta=False,allow_guarded_dynamic_range_delta=False,allow_csharp_import_delta=False,allow_local_scalar_loans_delta=False,allow_swift_import_delta=False,allow_local_shared_reborrows_delta=False,allow_zig_import_delta=False,allow_scoped_scalar_loans_delta=False,allow_cpp_import_delta=False,allow_project_dependency_intent_delta=False,allow_terminal_branch_loans_delta=False,allow_wat_import_delta=False,allow_project_dependency_activation_delta=False):
 rng=random.Random(93845);counts=collections.Counter();edge=[MIN,MIN+1,-9007199254740993,-64,-1,0,1,2,63,64,9007199254740993,MAX-1,MAX];pairs=list(itertools.product(edge,repeat=2))+[(rng.randint(MIN,MAX),rng.randint(MIN,MAX))for _ in range(50)]
 rows=[('mix',v)for v in pairs]+[('predicate',(p,q,*v))for p,q in itertools.product((False,True),repeat=2)for v in pairs[::2]]+[('update',(p,x))for p,x in itertools.product((False,True),edge+[rng.randint(MIN,MAX)for _ in range(32)])]+[('exact',()),('main',())]
 javac=[java,'-m','jdk.compiler/com.sun.tools.javac.Main','-Xlint:all','-Werror'];assert b'21.' in subprocess.run([java,'-version'],capture_output=True,check=True).stderr
 with tempfile.TemporaryDirectory() as td:
  root=Path(td)
  def typed(b,*args,reject=False):
   if not reject:return checked_invoke([b,'typed',*args],root)
   proc=subprocess.run([b,'typed',*args],cwd=root,capture_output=True,timeout=30)
   assert proc.returncode==1 and not proc.stdout and proc.stderr.startswith((b'DUR Genesis: ',b'DUR: Typed Java import ',b'DUR: Typed Java import:',b'DUR: usage: dur-genesis typed ir|check',b'DUR: File exists (os error 17)\n')), (args,proc.stderr)
   return proc.stderr
  ex,_=exact_capability_append(typed(ref,'capabilities'),new_export,allow_static_trait_dispatch_delta=trait,allow_java_import_delta=not reference_supports_java_import,allow_two_trait_methods_delta=allow_two_trait_methods_delta,allow_parallel_jobs_delta=allow_parallel_jobs_delta,allow_ts_import_delta=allow_ts_import_delta,allow_task_flow_delta=allow_task_flow_delta,allow_project_morph_delta=allow_project_morph_delta,allow_async_source_delta=allow_async_source_delta,allow_project_morph_verify_delta=allow_project_morph_verify_delta,allow_scalar_match_delta=allow_scalar_match_delta,allow_project_trinity_delta=allow_project_trinity_delta,allow_comptime_calls_delta=allow_comptime_calls_delta,allow_project_go_delta=allow_project_go_delta,allow_local_standard_sums_delta=allow_local_standard_sums_delta,allow_go_trinity_delta=allow_go_trinity_delta,allow_lexical_blocks_delta=allow_lexical_blocks_delta,allow_project_source_import_delta=allow_project_source_import_delta,allow_checked_array_get_delta=allow_checked_array_get_delta,allow_kotlin_import_delta=allow_kotlin_import_delta,allow_guarded_dynamic_range_delta=allow_guarded_dynamic_range_delta,allow_csharp_import_delta=allow_csharp_import_delta,allow_local_scalar_loans_delta=allow_local_scalar_loans_delta,allow_swift_import_delta=allow_swift_import_delta,allow_local_shared_reborrows_delta=allow_local_shared_reborrows_delta,allow_zig_import_delta=allow_zig_import_delta,allow_scoped_scalar_loans_delta=allow_scoped_scalar_loans_delta,allow_cpp_import_delta=allow_cpp_import_delta,allow_project_dependency_intent_delta=allow_project_dependency_intent_delta,allow_terminal_branch_loans_delta=allow_terminal_branch_loans_delta,allow_wat_import_delta=allow_wat_import_delta,allow_project_dependency_activation_delta=allow_project_dependency_activation_delta);assert typed(exe,'capabilities')==typed(dur,'capabilities')==ex
  for mut in (False,True):
   wd=root/str(mut);wd.mkdir();original=SOURCE.replace('x ^= 31L;','x |= 31L;')if mut else SOURCE;src=wd/'Original.java';src.write_text(original);before=snap(wd);dst=wd/'forbidden.dur'
   if reference_supports_java_import:
    expected_source=typed(ref,'import-source',src,'--from','java');assert snap(wd)==before;counts['prior_java_import_exact']+=1
   else:
    typed(ref,'import-source',src,'--from','java','--out',dst,reject=True);assert snap(wd)==before;counts['prior_java_refused']+=1
   source=wd/'source.dur';source.write_bytes(typed(exe,'import-source',src,'--from','java'))
   if reference_supports_java_import:assert source.read_bytes()==expected_source
   for b in (exe,dur):assert typed(b,'import-source',src,'--from','java')==source.read_bytes();counts['deterministic_cli']+=1
   wire=wd/'source.durir';wire.write_bytes(typed(exe,'ir',source));recovered=wd/'recover.dur';recovered.write_bytes(typed(exe,'recover',wire));assert a.structural(typed(exe,'ir',recovered))==a.structural(wire.read_bytes())
   export=wd/'DurProgram.java';export.write_bytes(typed(exe,'convert',wire,'--to','java'));checked_invoke([*javac,src,export],wd)
   wanted=[oracle(n,v,mut)for n,v in rows];changed=sum(oracle(n,v,False)!=w for(n,v),w in zip(rows,wanted));assert bool(changed)==mut
   def check(label,obs):
    assert len(obs)==len(wanted) and all(a.same(x,y)for x,y in zip(obs,wanted)),label
    counts[('mutant_'if mut else 'original_')+label]+=len(wanted)
    if mut:counts['expected_changes']+=changed
   for label,cls,prefix in [('java_original','Original',''),('java_reexport','DurProgram','dur_fn_')]:
    d=wd/'Driver.java';d.write_text('public final class Driver {public static void main(String[] args){'+''.join('System.out.println('+cls+'.'+prefix+n+'('+','.join(map(atom,v))+'));'for n,v in rows)+'}}');checked_invoke([*javac,'-cp',wd,d],wd)
    for mode in ([],['-Xint']):
     res=checked_invoke([java,*mode,'-cp',wd,'Driver'],wd).decode().splitlines();check(label+('_Xint'if mode else '_default'),[v=='true'if v in ('true','false')else int(v)for v in res])
   for b,f in ((exe,source),(exe,wire),(exe,recovered),(dur,wire)):check('vm',[a.value(a.vm(b,f,a.Case(n,v,w)))for (n,v),w in zip(rows,wanted)])
   before=snap(wd)
   for b in (exe,dur):
    typed(b,'import',export,'--from','java','--ir',wire,'--out',dst,reject=True);typed(b,'import-source',export,'--from','java','--out',dst,reject=True);typed(b,'import-source',src,'--from','java','--out',source,reject=True);assert snap(wd)==before;counts['no_write_metadata_wrapper_clobber']+=3
  header='public final class Bad { public static long f(long x){%s} public static long main(){return 42L;} }'
  bad=['return x+1L;','return x/2L;','return x>>>0L;','return 1L/0L;','return 1L<<64L;','return x==2L;','return Long.valueOf(x);','return 1;','return +1L;','return 0x10L;','return 1L | true;','return x++;','return -9223372036854775808L/-1L;','return 9223372036854775807L+1L;','return /* hidden */42L;','return (long)x;']
  for i,s in enumerate(bad):
   f=root/'Bad.java';f.write_text(header%s);before=snap(root)
   for b in (exe,dur):typed(b,'import-source',f,'--from','java','--out',root/'no.dur',reject=True);assert snap(root)==before;counts['unsupported_no_write']+=1
 return dict(candidate_sha256=a.sha(exe.read_bytes()),dur_sha256=a.sha(dur.read_bytes()),reference_sha256=a.sha(ref.read_bytes()),java_sha256=a.sha(java.read_bytes()),java_version=subprocess.run([java,'-version'],capture_output=True,check=True).stderr.decode().splitlines()[0],counts=dict(counts),proof=False,unexpected=0)
if __name__=='__main__':
 p=argparse.ArgumentParser()
 for n in ('dur','genesis','reference','java','report'):p.add_argument('--'+n,type=Path,required=True)
 p.add_argument('--allow-static-trait-dispatch-delta',action='store_true');p.add_argument('--reference-supports-java-import',action='store_true');p.add_argument('--allow-two-trait-methods-delta',action='store_true');p.add_argument('--new-export');p.add_argument('--allow-parallel-jobs-delta',action='store_true');p.add_argument('--allow-ts-import-delta',action='store_true');p.add_argument('--allow-task-flow-delta',action='store_true');p.add_argument('--allow-project-morph-delta',action='store_true');p.add_argument('--allow-async-source-delta',action='store_true');p.add_argument('--allow-project-morph-verify-delta',action='store_true');p.add_argument('--allow-scalar-match-delta',action='store_true');p.add_argument('--allow-project-trinity-delta',action='store_true');p.add_argument('--allow-comptime-calls-delta',action='store_true');p.add_argument('--allow-project-go-delta',action='store_true');p.add_argument('--allow-local-standard-sums-delta',action='store_true');p.add_argument('--allow-go-trinity-delta',action='store_true');p.add_argument('--allow-lexical-blocks-delta',action='store_true');p.add_argument('--allow-project-source-import-delta',action='store_true');p.add_argument('--allow-checked-array-get-delta',action='store_true');p.add_argument('--allow-kotlin-import-delta',action='store_true');p.add_argument('--allow-guarded-dynamic-range-delta',action='store_true');p.add_argument('--allow-csharp-import-delta',action='store_true');p.add_argument('--allow-local-scalar-loans-delta',action='store_true');p.add_argument('--allow-swift-import-delta',action='store_true');p.add_argument('--allow-local-shared-reborrows-delta',action='store_true');p.add_argument('--allow-zig-import-delta',action='store_true');p.add_argument('--allow-scoped-scalar-loans-delta',action='store_true');p.add_argument('--allow-cpp-import-delta',action='store_true');p.add_argument('--allow-project-dependency-intent-delta',action='store_true');p.add_argument('--allow-terminal-branch-loans-delta',action='store_true');p.add_argument('--allow-wat-import-delta',action='store_true');p.add_argument('--allow-project-dependency-activation-delta',action='store_true');u=p.parse_args();u.report.write_text(json.dumps(qualify(*[getattr(u,n).resolve()for n in ('dur','genesis','reference','java')],u.allow_static_trait_dispatch_delta,u.reference_supports_java_import,u.allow_two_trait_methods_delta,u.new_export,u.allow_parallel_jobs_delta,u.allow_ts_import_delta,u.allow_task_flow_delta,u.allow_project_morph_delta,u.allow_async_source_delta,u.allow_project_morph_verify_delta,u.allow_scalar_match_delta,u.allow_project_trinity_delta,u.allow_comptime_calls_delta,u.allow_project_go_delta,u.allow_local_standard_sums_delta,u.allow_go_trinity_delta,u.allow_lexical_blocks_delta,u.allow_project_source_import_delta,u.allow_checked_array_get_delta,u.allow_kotlin_import_delta,u.allow_guarded_dynamic_range_delta,u.allow_csharp_import_delta,u.allow_local_scalar_loans_delta,u.allow_swift_import_delta,u.allow_local_shared_reborrows_delta,u.allow_zig_import_delta,u.allow_scoped_scalar_loans_delta,u.allow_cpp_import_delta,u.allow_project_dependency_intent_delta,u.allow_terminal_branch_loans_delta,u.allow_wat_import_delta,u.allow_project_dependency_activation_delta),indent=2)+'\n')
