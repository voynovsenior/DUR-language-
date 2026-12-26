"""Independent strict offline C# Roslyn and actual CLR checked exporter qualification."""
import argparse,collections,itertools,json,random,subprocess,tempfile
from pathlib import Path
import acceptance32 as a
from acceptance34 import checked_invoke
from acceptance46_registry import snap
from expected_js_wrapper_delta import expected_export
MIN=-(1<<63);MAX=(1<<63)-1
SOURCE='''int blend(int a,int b){return (a^b)&-1;}
int ordering(int a,int b){int x=a+1;return x+(1/b);}
int remshift(int a,int b){int x=a%b;return x<<b;}
bool guarded(bool flag,int a,int b){return flag && (a/b)>1;}
bool guardor(bool flag,int a,int b){return flag || (a<<b)==0;}
int choose(bool flag,int a,int b){if(flag){return -a;}else{return a-b;}}
int right(int a,int b){return a>>b;}
int mixed(int a,bool b){mut int x=a;for(int i in -3..2){x^=i;}if(b){x|=16;}else{x&=-8;}for(int j in 1..4){x^=j;}return x;}
int main(){return blend(42,0);}
'''
class Trap(Exception):pass
def chk(n):
    if not MIN<=n<=MAX:raise Trap('overflow')
    return n
def quotient(x,y):
    if y==0:raise Trap('division_by_zero')
    if x==MIN and y==-1:raise Trap('overflow')
    r=abs(x)//abs(y)
    return r if (x<0)==(y<0) else -r
def shift(x,y,left):
    if not 0<=y<=63:raise Trap('invalid_shift')
    return chk(x<<y) if left else x>>y
def oracle(name,ar,mut):
    try:
        if name=='blend':x,y=ar;return (x|y if mut else x^y)&-1
        if name=='ordering':x,y=ar;return chk(chk(x+1)+quotient(1,y))
        if name=='remshift':x,y=ar;return shift(x-quotient(x,y)*y,y,True)
        if name=='guarded':b,x,y=ar;return b and quotient(x,y)>1
        if name=='guardor':b,x,y=ar;return b or shift(x,y,True)==0
        if name=='choose':b,x,y=ar;return chk(-x) if b else chk(x-y)
        if name=='right':x,y=ar;return shift(x,y,False)
        if name=='mixed':
            x,b=ar
            for i in range(-3,2):x^=i
            x=x|16 if b else x&-8
            for j in range(1,4):x^=j
            return x
        if name=='main':return 42
        assert False,name
    except Trap as e:return str(e)
HEADER=r"""using System;
using System.Globalization;
public static class Driver {
static void Report(Func<object> f) {
 try { object v=f(); if(v is bool b) Console.WriteLine("b:"+(b?"true":"false"));else if(v is long n) Console.WriteLine("i:"+n.ToString(CultureInfo.InvariantCulture));else throw new Exception("wrong return type");}
 catch(DurProgram.DurTrap e){Console.WriteLine("t:"+(e.Kind switch{DurProgram.DurError.Overflow=>"overflow",DurProgram.DurError.DivisionByZero=>"division_by_zero",DurProgram.DurError.InvalidShift=>"invalid_shift",_=>throw new Exception()}));}
}
"""
def atom(v):
    if type(v) is bool:return str(v).lower()
    if v==MIN:return 'long.MinValue'
    return str(v)+'L'
def driver(rows):
    return HEADER+'\npublic static int Main(){\n'+''.join('Report(()=>DurProgram.dur_fn_'+name+'('+','.join(map(atom,ar))+'));\n' for name,ar in rows)+'return 0;}}\n'
def parse(s):
    k,v=s.split(':',1)
    if k=='i':return int(v)
    if k=='b':assert v in ('true','false');return v=='true'
    assert k=='t';return v
BAD_RUNTIME=[
 'DurProgram.dur_fn_blend(1,2L)','DurProgram.dur_fn_blend(true,2L)','DurProgram.dur_fn_blend(1.0,2L)',
 'DurProgram.dur_fn_blend((ulong)1,2L)','DurProgram.dur_fn_blend(null,2L)','DurProgram.dur_fn_blend("1",2L)',
 'DurProgram.dur_fn_blend((short)1,2L)','DurProgram.dur_fn_blend((decimal)1,2L)',
 'DurProgram.dur_fn_guarded(1L,1L,2L)','DurProgram.dur_fn_guarded(null,1L,2L)']
BAD_COMPILE=['DurProgram.dur_fn_blend(1L);','DurProgram.dur_fn_blend(1L,2L,3L);','int x=DurProgram.dur_fn_blend(1L,2L);','long x=DurProgram.dur_fn_guarded(true,1L,2L);']
def exact_capability_append(previous,new_export,allow_generic_two_scalar_delta=False,allow_generic_marker_delta=False,allow_js_import_delta=False,allow_static_trait_dispatch_delta=False,allow_java_import_delta=False,allow_two_trait_methods_delta=False,allow_parallel_jobs_delta=False,allow_ts_import_delta=False,allow_task_flow_delta=False,allow_project_morph_delta=False,allow_async_source_delta=False,allow_project_morph_verify_delta=False,allow_scalar_match_delta=False,allow_project_trinity_delta=False,allow_comptime_calls_delta=False,allow_project_go_delta=False,allow_local_standard_sums_delta=False,allow_go_trinity_delta=False,allow_lexical_blocks_delta=False,allow_project_source_import_delta=False,allow_checked_array_get_delta=False,allow_kotlin_import_delta=False,allow_guarded_dynamic_range_delta=False,allow_csharp_import_delta=False,allow_local_scalar_loans_delta=False,allow_swift_import_delta=False,allow_local_shared_reborrows_delta=False,allow_zig_import_delta=False,allow_scoped_scalar_loans_delta=False,allow_cpp_import_delta=False,allow_project_dependency_intent_delta=False,allow_terminal_branch_loans_delta=False,allow_wat_import_delta=False,allow_project_dependency_activation_delta=False,allow_project_source_import_rust_delta=False,allow_project_dependency_resolution_delta=False,allow_project_source_import_c_delta=False,allow_project_dependency_graph_resolution_delta=False,allow_project_python_delta=False,allow_project_dependency_graph_lock_delta=False,allow_project_python_trinity_delta=False,allow_package_metadata_delta=False,allow_python_project_source_import_delta=False,allow_registry_metadata_delta=False,allow_project_javascript_delta=False,allow_project_typescript_delta=False,allow_typescript_project_source_import_delta=False,allow_multi_static_traits_delta=False,allow_javascript_project_source_import_delta=False,allow_static_trait_defaults_delta=False,allow_generic_static_trait_delta=False,allow_project_cpp_delta=False,allow_project_cpp_trinity_delta=False,allow_generic_receiver_chains_delta=False,allow_cpp_project_source_import_delta=False,allow_nonterminal_branch_loans_delta=False,allow_project_kotlin_delta=False,allow_shadowed_scalar_loans_delta=False):
    names=json.loads(previous)['export']
    if allow_generic_two_scalar_delta:
        old=b'"generic_specialization":"explicit Bool and/or i64 per single-parameter template; deterministic multi names; nested concrete calls"'
        new=b'"generic_specialization":"explicit Bool and/or i64 for one or two independent scalar parameters per template; deterministic multi names; nested concrete calls"'
        assert previous.count(old)==1 and new not in previous
        previous=previous.replace(old,new,1)
    if allow_generic_marker_delta:
        old=b'"generic_specialization":"explicit Bool and/or i64 for one or two independent scalar parameters per template; deterministic multi names; nested concrete calls"'
        new=old[:-1]+b'; empty scalar marker bounds"'
        assert previous.count(old)==1 and new not in previous
        previous=previous.replace(old,new,1)
    if allow_js_import_delta:
        old=b'"source_import_languages":["c","rust","python","go"],'
        new=b'"source_import_languages":["c","rust","python","go","javascript"],"source_import_javascript":"canonical JSDoc bigint/boolean signatures and scalar locals; strict equality, bitwise, statically checked arithmetic, bounded root writes/joins; no coercion, arbitrary JS or metadata import",'
        assert previous.count(old)==1 and new not in previous
        previous=previous.replace(old,new,1)
    if allow_static_trait_dispatch_delta:
        old=b'"metadata_import":["c","rust","python","go"]'
        new=b'"static_trait_dispatch":"one explicit pure static scalar value method; Bool/i64 implementations; no dynamic dispatch or defaults",'+old
        assert previous.count(old)==1 and new not in previous and b'"static_trait_dispatch"' not in previous
        previous=previous.replace(old,new,1)
    if allow_java_import_delta:
        old=b'"source_import_languages":["c","rust","python","go","javascript"],'
        new=b'"source_import_languages":["c","rust","python","go","javascript","java"],"source_import_java":"one public final class of public static primitive long/boolean methods; explicit locals, static checked L-suffixed arithmetic, signed bitwise, root scalar writes/joins; no Java objects, coercion or metadata import",'
        assert previous.count(old)==1 and new not in previous and b'"source_import_java"' not in previous
        previous=previous.replace(old,new,1)
    if allow_two_trait_methods_delta:
        old=b'"static_trait_dispatch":"one explicit pure static scalar value method; Bool/i64 implementations; no dynamic dispatch or defaults"'
        new=b'"static_trait_dispatch":"one or two explicit pure static scalar value methods; Bool/i64 implementations; no dynamic dispatch or defaults"'
        assert previous.count(old)==1 and new not in previous
        previous=previous.replace(old,new,1)
    if allow_parallel_jobs_delta:
        old=b'"metadata_import":["c","rust","python","go"]'
        new=b'"parallel_jobs":"bounded actual host workers for independent pure typed VM jobs; deterministic input order; no shared mutable user state",'+old
        assert previous.count(old)==1 and new not in previous and b'"parallel_jobs"' not in previous
        previous=previous.replace(old,new,1)
    if allow_ts_import_delta:
        old=b'"source_import_languages":["c","rust","python","go","javascript","java"],'
        new=b'"source_import_languages":["c","rust","python","go","javascript","java","typescript"],"source_import_typescript":"explicit bigint/boolean signatures and scalar locals; strict equality, bitwise, statically checked arithmetic, bounded root writes/joins; no coercion, arbitrary TypeScript or metadata import",'
        assert previous.count(old)==1 and new not in previous and b'"source_import_typescript"' not in previous
        previous=previous.replace(old,new,1)
    if allow_task_flow_delta:
        old=b'"metadata_import":["c","rust","python","go"]'
        new=b'"task_flow":"bounded typed predecessor results, actual ready-wave workers, deterministic trap-dependent cancellation; no language async or external cancellation",'+old
        assert previous.count(old)==1 and new not in previous and b'"task_flow"' not in previous
        previous=previous.replace(old,new,1)
    if allow_project_morph_delta:
        old=b'"project_manager":true,"project_inventory":true'
        new=b'"project_manager":true,"project_morph":"pinned typed DURPROJECT2/3 flat declaration-unit C11/Rust export; checked artifact, editable target modules, provenance; no dependencies, execution or proof","project_inventory":true'
        assert previous.count(old)==1 and new not in previous and b'"project_morph"' not in previous
        previous=previous.replace(old,new,1)
    if allow_async_source_delta:
        old=b'"metadata_import":["c","rust","python","go"]'
        new=b'"async_source":"bounded structured async flow source with typed named futures, explicit spawn and await dependencies; no general language async or detached tasks",'+old
        assert previous.count(old)==1 and new not in previous and b'"async_source"' not in previous
        previous=previous.replace(old,new,1)
    if allow_project_morph_verify_delta:
        old=b'"project_morph":"pinned typed DURPROJECT2/3 flat declaration-unit C11/Rust export; checked artifact, editable target modules, provenance; no dependencies, execution or proof",'
        new=old+b'"project_morph_verify":"regenerate pinned typed C11/Rust project; exact directory membership and bytes including metadata; read-only, no execution or proof",'
        assert previous.count(old)==1 and new not in previous and b'"project_morph_verify"' not in previous
        previous=previous.replace(old,new,1)
    if allow_scalar_match_delta:
        old=b'"metadata_import":["c","rust","python","go"]'
        new=b'"scalar_match":"existing exhaustive Bool match; bounded root terminal signed i64 literals with mandatory final default and single scrutinee evaluation",'+old
        assert previous.count(old)==1 and new not in previous and b'"scalar_match"' not in previous
        previous=previous.replace(old,new,1)
    if allow_project_trinity_delta:
        old=b'"project_morph_verify":"regenerate pinned typed C11/Rust project; exact directory membership and bytes including metadata; read-only, no execution or proof",'
        new=old+b'"project_morph_trinity":"finite Linux native C11/Rust project differential; exact regenerated modules, pinned same-host ELF compiler and artifact, trusted host dependencies, coarse arithmetic trap comparison; no sandbox or proof",'
        assert previous.count(old)==1 and new not in previous and b'"project_morph_trinity"' not in previous
        previous=previous.replace(old,new,1)
    if allow_comptime_calls_delta:
        old=b'"metadata_import":["c","rust","python","go"]'
        new=b'"comptime_calls":"bounded explicit scalar compile-time pure calls and prior comptime values under checked IR8 VM; no runtime inputs or effects",'+old
        assert previous.count(old)==1 and new not in previous and b'"comptime_calls"' not in previous
        previous=previous.replace(old,new,1)
    if allow_project_go_delta:
        changes=[(b'"project_morph":"pinned typed DURPROJECT2/3 flat declaration-unit C11/Rust export; checked artifact, editable target modules, provenance; no dependencies, execution or proof"',b'"project_morph":"pinned typed DURPROJECT2/3 flat declaration-unit C11/Rust/Go export; checked artifact, editable target modules, provenance; no dependencies, execution or proof"'),(b'"project_morph_verify":"regenerate pinned typed C11/Rust project; exact directory membership and bytes including metadata; read-only, no execution or proof"',b'"project_morph_verify":"regenerate pinned typed C11/Rust/Go project; exact directory membership and bytes including metadata; read-only, no execution or proof"')]
        for old,new in changes:
            assert previous.count(old)==1 and new not in previous
            previous=previous.replace(old,new,1)
    if allow_local_standard_sums_delta:
        old=b'"metadata_import":["c","rust","python","go"]'
        new=b'"local_standard_sums":"explicit local Option and Result with Bool/i64 payloads, bounded static or single selecting-if terminal match; no sum ABI or propagation operator",'+old
        assert previous.count(old)==1 and new not in previous and b'"local_standard_sums"' not in previous
        previous=previous.replace(old,new,1)
    if allow_go_trinity_delta:
        old=b'"project_morph_trinity":"finite Linux native C11/Rust project differential; exact regenerated modules, pinned same-host ELF compiler and artifact, trusted host dependencies, coarse arithmetic trap comparison; no sandbox or proof"'
        new=b'"project_morph_trinity":"finite Linux native C11/Rust/Go project differential; exact regenerated modules, pinned same-host ELF compiler and artifact, trusted host dependencies, coarse arithmetic trap comparison; no sandbox or proof"'
        assert previous.count(old)==1 and new not in previous
        previous=previous.replace(old,new,1)
    if allow_lexical_blocks_delta:
        old=b'"metadata_import":["c","rust","python","go"]'
        new=b'"lexical_blocks":"bounded root scalar lexical blocks with explicit locals, shadowing and linear mutable assignments; no branch-local scope or reference lifetime lowering",'+old
        assert previous.count(old)==1 and new not in previous and b'"lexical_blocks"' not in previous
        previous=previous.replace(old,new,1)
    if allow_project_source_import_delta:
        old=b'"project_inventory":true'
        new=b'"project_source_import":"pinned source-only Go package durproject flat declaration units; exact manifest and file hashes, checked static scalar semantics, editable locked DURPROJECT3; no dependencies, execution or proof",'+old
        assert previous.count(old)==1 and new not in previous and b'"project_source_import"' not in previous
        previous=previous.replace(old,new,1)
    if allow_checked_array_get_delta:
        old=b'"metadata_import":["c","rust","python","go"]'
        new=b'"checked_array_get":"bounded immutable Bool/i64 array_get terminal Option match with single dynamic index evaluation and explicit None for out of bounds; direct dynamic indexing unsupported",'+old
        assert previous.count(old)==1 and new not in previous and b'"checked_array_get"' not in previous
        previous=previous.replace(old,new,1)
    if allow_kotlin_import_delta:
        old=b'"source_import_languages":["c","rust","python","go","javascript","java","typescript"],'
        new=b'"source_import_languages":["c","rust","python","go","javascript","java","typescript","kotlin"],"source_import_kotlin":"explicit Kotlin Long/Boolean top-level functions, scalar locals, statically checked L-suffixed arithmetic, signed infix bitwise, root scalar writes/joins; no coercion, shifts, arbitrary Kotlin or metadata import",'
        assert previous.count(old)==1 and new not in previous and b'"source_import_kotlin"' not in previous
        previous=previous.replace(old,new,1)
    if allow_guarded_dynamic_range_delta:
        old=b'"metadata_import":'
        new=b'"guarded_dynamic_range":"bounded dynamic range 0..n guarded by explicit 0<=n<=K parameter check and user fallback; K<=7 finite selected literal helper, no general loop",'+old
        assert previous.count(old)==1 and new not in previous
        previous=previous.replace(old,new)
    if allow_csharp_import_delta:
        old=b'"source_import_languages":["c","rust","python","go","javascript","java","typescript","kotlin"],'
        new=b'"source_import_languages":["c","rust","python","go","javascript","java","typescript","kotlin","csharp"],"source_import_csharp":"explicit C# public static scalar methods in one static class, long/bool locals, statically checked L-suffixed arithmetic, signed bitwise, root scalar writes/joins; no coercion, shifts, arbitrary C# or metadata import",'
        assert previous.count(old)==1 and new not in previous and b'"source_import_csharp"' not in previous
        previous=previous.replace(old,new)
    if allow_local_scalar_loans_delta:
        old=b'"metadata_import":'
        new=b'"local_scalar_loans":"explicit local shared/exclusive Bool/i64 reference loans checked by original ownership analysis then scalar owner substitution; no reference ABI or escape",'+old
        assert previous.count(old)==1 and new not in previous and b'"local_scalar_loans"' not in previous
        previous=previous.replace(old,new,1)
    if allow_swift_import_delta:
        old=b'"source_import_languages":["c","rust","python","go","javascript","java","typescript","kotlin","csharp"],'
        new=b'"source_import_languages":["c","rust","python","go","javascript","java","typescript","kotlin","csharp","swift"],"source_import_swift":"explicit Swift Int64/Bool functions and locals, checked Int64 decimal literals/arithmetic, signed bitwise, root scalar writes/joins; no coercion, shifts, arbitrary Swift or metadata import",'
        assert previous.count(old)==1 and new not in previous and b'"source_import_swift"' not in previous
        previous=previous.replace(old,new,1)
    if allow_local_shared_reborrows_delta:
        old=b'"metadata_import":'
        new=b'"local_shared_reborrows":"bounded explicit shared Bool/i64 reborrow chains from checked local loans; exclusive parent conflicts checked before erasure; no exclusive reborrow or reference ABI",'+old
        assert previous.count(old)==1 and new not in previous and b'"local_shared_reborrows"' not in previous
        previous=previous.replace(old,new,1)
    if allow_zig_import_delta:
        old=b'"source_import_languages":["c","rust","python","go","javascript","java","typescript","kotlin","csharp","swift"],'
        new=b'"source_import_languages":["c","rust","python","go","javascript","java","typescript","kotlin","csharp","swift","zig"],"source_import_zig":"explicit Zig pub fn i64/bool scalar functions, typed const/var locals, checked @as literals and arithmetic/@divTrunc/@rem, signed bitwise, root scalar writes/joins; no coercion, shifts, arbitrary Zig or metadata import",'
        assert previous.count(old)==1 and new not in previous and b'"source_import_zig"' not in previous
        previous=previous.replace(old,new,1)
    if allow_scoped_scalar_loans_delta:
        old=b'"metadata_import":'
        new=b'"scoped_scalar_loans":"bounded linear lexical blocks with checked direct Bool/i64 loans and shared reborrows; no shadowing in loan functions, branch-local loans or reference escape",'+old
        assert previous.count(old)==1 and new not in previous and b'"scoped_scalar_loans"' not in previous
        previous=previous.replace(old,new,1)
    if allow_cpp_import_delta:
        old=b'"source_import_languages":["c","rust","python","go","javascript","java","typescript","kotlin","csharp","swift","zig"],'
        new=b'"source_import_languages":["c","rust","python","go","javascript","java","typescript","kotlin","csharp","swift","zig","cpp"],"source_import_cpp":"explicit C++17 namespace dur_source std::int64_t/bool scalar functions, typed root locals, checked brace literals/arithmetic, signed bitwise, root scalar writes/joins; no coercion, shifts, arbitrary C++ or metadata import",'
        assert previous.count(old)==1 and new not in previous and b'"source_import_cpp"' not in previous
        previous=previous.replace(old,new,1)
    if allow_project_dependency_intent_delta:
        old=b'"project_inventory":'
        new=b'"project_dependency_intent":"canonical pinned local direct dependency edit plan and no-clobber dur.deps.next staging; no active edit, resolution or execution",'+old
        assert previous.count(old)==1 and new not in previous and b'"project_dependency_intent"' not in previous
        previous=previous.replace(old,new,1)
    if allow_terminal_branch_loans_delta:
        old=b'"metadata_import":'
        new=b'"terminal_branch_loans":"bounded final root if with branch-local checked scalar loans; selected pure scalar continuation helpers, no escaping reference or branch join",'+old
        assert previous.count(old)==1 and new not in previous and b'"terminal_branch_loans"' not in previous
        previous=previous.replace(old,new,1)
    if allow_wat_import_delta:
        old=b'"source_import_languages":["c","rust","python","go","javascript","java","typescript","kotlin","csharp","swift","zig","cpp"],'
        new=b'"source_import_languages":["c","rust","python","go","javascript","java","typescript","kotlin","csharp","swift","zig","cpp","wat"],"source_import_wat":"explicit named exported flat WebAssembly text i64 stacks, read-only named parameters, prior scalar calls, signed bitwise and statically checked arithmetic/div/rem; no wrap, shifts, state, arbitrary WAT or metadata import",'
        assert previous.count(old)==1 and new not in previous and b'"source_import_wat"' not in previous
        previous=previous.replace(old,new,1)
    if allow_project_dependency_activation_delta:
        old=b'"project_inventory":'
        new=b'"project_dependency_activation":"pinned direct dependency proposal activation into a new isolated locked project; no active source or registry mutation, linking or execution",'+old
        assert previous.count(old)==1 and new not in previous and b'"project_dependency_activation"' not in previous
        previous=previous.replace(old,new,1)
    if allow_project_source_import_rust_delta:
        old=b'"project_source_import":"pinned source-only Go package durproject flat declaration units; exact manifest and file hashes, checked static scalar semantics, editable locked DURPROJECT3; no dependencies, execution or proof",'
        new=old+b'"project_source_import_rust":"pinned source-only Rust crate durproject flat public scalar declaration units; exact manifest, canonical local include list and file hashes, checked static semantics, editable locked DURPROJECT3; no Cargo, dependencies, execution or proof",'
        assert previous.count(old)==1 and new not in previous and b'"project_source_import_rust"' not in previous
        previous=previous.replace(old,new,1)
    if allow_project_dependency_resolution_delta:
        old=b'"project_inventory":'
        new=b'"project_dependency_resolution":"pinned canonical local registry catalog and deterministic bounded direct numeric version selection; no linking, transitive resolution or execution",'+old
        assert previous.count(old)==1 and new not in previous and b'"project_dependency_resolution"' not in previous
        previous=previous.replace(old,new,1)
    if allow_project_source_import_c_delta:
        old=b'"project_source_import_rust":"pinned source-only Rust crate durproject flat public scalar declaration units; exact manifest, canonical local include list and file hashes, checked static semantics, editable locked DURPROJECT3; no Cargo, dependencies, execution or proof",'
        new=old+b'"project_source_import_c":"pinned source-only C11 library durproject flat dp_ scalar units; exact manifest, canonical header prototypes and file hashes, dp_entry maps to main, editable locked DURPROJECT3; no arbitrary preprocessing, dependencies, execution or proof",'
        assert previous.count(old)==1 and new not in previous and b'"project_source_import_c"' not in previous
        previous=previous.replace(old,new,1)
    if allow_project_dependency_graph_resolution_delta:
        old=b'"project_inventory":'
        new=b'"project_dependency_graph_resolution":"pinned complete external local dependency graph; deterministic bounded acyclic numeric backtracking and dependency-first order; no package-native metadata, linking or execution",'+old
        assert previous.count(old)==1 and new not in previous and b'"project_dependency_graph_resolution"' not in previous
        previous=previous.replace(old,new,1)
    if allow_project_python_delta:
        for old,new in ((b'"project_morph":"pinned typed DURPROJECT2/3 flat declaration-unit C11/Rust/Go export; checked artifact, editable target modules, provenance; no dependencies, execution or proof",',b'"project_morph":"pinned typed DURPROJECT2/3 flat declaration-unit C11/Rust/Go/Python export; checked artifact, editable target modules, provenance; no dependencies, execution or proof",'),(b'"project_morph_verify":"regenerate pinned typed C11/Rust/Go project; exact directory membership and bytes including metadata; read-only, no execution or proof",',b'"project_morph_verify":"regenerate pinned typed C11/Rust/Go/Python project; exact directory membership and bytes including metadata; read-only, no execution or proof",')):
            assert previous.count(old)==1 and new not in previous
            previous=previous.replace(old,new,1)
    if allow_project_dependency_graph_lock_delta:
        old=b'"project_inventory":'
        new=b'"project_dependency_graph_lock":"no-clobber dedicated external graph lock and independently pinned byte-exact canonical solver recheck; no active dependency change, linking or execution",'+old
        assert previous.count(old)==1 and new not in previous and b'"project_dependency_graph_lock"' not in previous
        previous=previous.replace(old,new,1)
    if allow_project_python_trinity_delta:
        old=b'"project_source_import":';new=b'"project_morph_trinity_python":"finite Linux Python project differential; exact regenerated modules and driver, pinned same-host ELF interpreter, trusted host Python runtime, coarse arithmetic trap comparison; no compiled artifact, sandbox or proof","project_source_import":'
        assert previous.count(old)==1 and b'"project_morph_trinity_python"' not in previous
        previous=previous.replace(old,new,1)
    if allow_package_metadata_delta:
        old=b'"project_inventory":';new=b'"package_canonical_metadata":"canonical pinned local package manifest/source/lock/IR hashes and logical resource envelope metadata plus independent byte-exact recheck; no execution or signature","project_inventory":'
        assert previous.count(old)==1 and b'"package_canonical_metadata"' not in previous
        previous=previous.replace(old,new,1)
    if allow_python_project_source_import_delta:
        old=b'"project_source_import_c":';new=b'"project_source_import_python":"pinned flat independent typed Python modules and exact entry imports; editable locked DURPROJECT3; no dependencies or execution","project_source_import_c":'
        assert previous.count(old)==1 and b'"project_source_import_python"' not in previous
        previous=previous.replace(old,new,1)
    if allow_registry_metadata_delta:
        old=b'"project_inventory":';new=b'"registry_canonical_metadata":"read-only content-addressed package metadata and independent canonical verification via exact caller pin; no catalog trust, signature or execution","project_inventory":'
        assert previous.count(old)==1 and b'"registry_canonical_metadata"' not in previous
        previous=previous.replace(old,new,1)
    if allow_project_javascript_delta:
        old=b'"project_morph":"pinned typed DURPROJECT2/3 flat declaration-unit C11/Rust/Go/Python export; checked artifact, editable target modules, provenance; no dependencies, execution or proof",';new=b'"project_morph":"pinned typed DURPROJECT2/3 flat declaration-unit C11/Rust/Go/Python/JavaScript export; checked artifact, editable target modules, provenance; no dependencies, execution or proof",'
        assert previous.count(old)==1 and new not in previous
        previous=previous.replace(old,new,1)
        old=b'"project_morph_verify":"regenerate pinned typed C11/Rust/Go/Python project; exact directory membership and bytes including metadata; read-only, no execution or proof",';new=b'"project_morph_verify":"regenerate pinned typed C11/Rust/Go/Python/JavaScript project; exact directory membership and bytes including metadata; read-only, no execution or proof",'
        assert previous.count(old)==1 and new not in previous
        previous=previous.replace(old,new,1)
    if allow_project_typescript_delta:
        old=b'"project_morph":"pinned typed DURPROJECT2/3 flat declaration-unit C11/Rust/Go/Python/JavaScript export; checked artifact, editable target modules, provenance; no dependencies, execution or proof",';new=b'"project_morph":"pinned typed DURPROJECT2/3 flat declaration-unit C11/Rust/Go/Python/JavaScript/TypeScript export; checked artifact, editable target modules, provenance; no dependencies, execution or proof",'
        assert previous.count(old)==1 and new not in previous
        previous=previous.replace(old,new,1)
        old=b'"project_morph_verify":"regenerate pinned typed C11/Rust/Go/Python/JavaScript project; exact directory membership and bytes including metadata; read-only, no execution or proof",';new=b'"project_morph_verify":"regenerate pinned typed C11/Rust/Go/Python/JavaScript/TypeScript project; exact directory membership and bytes including metadata; read-only, no execution or proof",'
        assert previous.count(old)==1 and new not in previous
        previous=previous.replace(old,new,1)
    if allow_typescript_project_source_import_delta:
        old=b'"project_source_import_c":';new=b'"project_source_import_typescript":"pinned flat independent typed TypeScript ESM modules and exact entry imports; editable locked DURPROJECT3; no dependencies or execution","project_source_import_c":'
        assert previous.count(old)==1 and b'"project_source_import_typescript"' not in previous
        previous=previous.replace(old,new,1)
    if allow_multi_static_traits_delta:
        old=b'"parallel_jobs":';new=b'"multi_static_trait_dispatch":"up to four independent named pure static scalar traits, one or two methods each, explicit Bool/i64 receiver; no inheritance, defaults, dynamic dispatch or generic combination","parallel_jobs":'
        assert previous.count(old)==1 and b'"multi_static_trait_dispatch"' not in previous
        previous=previous.replace(old,new,1)
    if allow_javascript_project_source_import_delta:
        old=b'"project_source_import_c":';new=b'"project_source_import_javascript":"pinned flat independent JSDoc typed JavaScript ESM modules and exact entry imports; editable locked DURPROJECT3; no dependencies or execution","project_source_import_c":'
        assert previous.count(old)==1 and b'"project_source_import_javascript"' not in previous
        previous=previous.replace(old,new,1)
    if allow_static_trait_defaults_delta:
        old=b'"multi_static_trait_dispatch":';new=b'"static_trait_defaults":"pure bounded static scalar value defaults instantiating each declared Bool/i64 receiver; original frontend rechecks even overridden bodies; no dynamic dispatch or aggregate receivers","multi_static_trait_dispatch":'
        assert previous.count(old)==1 and b'"static_trait_defaults"' not in previous
        previous=previous.replace(old,new,1)
    if allow_generic_static_trait_delta:
        old=b'"static_trait_defaults":';new=b'"generic_static_trait_dispatch":"explicit scalar generic specialization with direct named generic input receivers and direct pure static trait bounds; concrete static erasure; no dynamic dispatch, projections or aggregate types","static_trait_defaults":'
        assert previous.count(old)==1 and b'"generic_static_trait_dispatch"' not in previous
        previous=previous.replace(old,new,1)
    if allow_project_cpp_delta:
        old=b'"project_morph":"pinned typed DURPROJECT2/3 flat declaration-unit C11/Rust/Go/Python/JavaScript/TypeScript export; checked artifact, editable target modules, provenance; no dependencies, execution or proof",';new=b'"project_morph":"pinned typed DURPROJECT2/3 flat declaration-unit C11/Rust/Go/Python/JavaScript/TypeScript/C++17 export; checked artifact, editable target modules, provenance; no dependencies, execution or proof",'
        assert previous.count(old)==1 and new not in previous
        previous=previous.replace(old,new,1)
        old=b'"project_morph_verify":"regenerate pinned typed C11/Rust/Go/Python/JavaScript/TypeScript project; exact directory membership and bytes including metadata; read-only, no execution or proof",';new=b'"project_morph_verify":"regenerate pinned typed C11/Rust/Go/Python/JavaScript/TypeScript/C++17 project; exact directory membership and bytes including metadata; read-only, no execution or proof",'
        assert previous.count(old)==1 and new not in previous
        previous=previous.replace(old,new,1)
    if allow_project_cpp_trinity_delta:
        old=b'"project_morph_trinity_python":';new=b'"project_morph_trinity_cpp":"finite Linux C++17 project differential; exact regenerated modules, pinned same-host ELF compiler and artifact, trusted host dependencies, exact arithmetic trap categories; no sandbox or proof","project_morph_trinity_python":'
        assert previous.count(old)==1 and b'"project_morph_trinity_cpp"' not in previous
        previous=previous.replace(old,new,1)
    if allow_generic_receiver_chains_delta:
        old=b'"generic_static_trait_dispatch":';new=b'"generic_static_trait_receiver_chains":"pure abstract static dispatch through typed immutable root locals and nested Self-returning methods, preserving evaluation order; no arbitrary receiver expressions or dynamic dispatch","generic_static_trait_dispatch":'
        assert previous.count(old)==1 and b'"generic_static_trait_receiver_chains"' not in previous
        previous=previous.replace(old,new,1)
    if allow_cpp_project_source_import_delta:
        old=b'"project_source_import_c":';new=b'"project_source_import_cpp":"pinned flat typed C++17 namespace units and exact header prototypes; editable locked DURPROJECT3; no dependencies or execution","project_source_import_c":'
        assert previous.count(old)==1 and b'"project_source_import_cpp"' not in previous
        previous=previous.replace(old,new,1)
    if allow_nonterminal_branch_loans_delta:
        old=b'"terminal_branch_loans":';new=b'"nonterminal_branch_loans":"one bounded root loan-containing nonterminal if with lexical arm scope and selected loan-free scalar continuation; no escaping references or reference ABI","terminal_branch_loans":'
        assert previous.count(old)==1 and b'"nonterminal_branch_loans"' not in previous
        previous=previous.replace(old,new,1)
    if allow_project_kotlin_delta:
        old=b'"project_morph":"pinned typed DURPROJECT2/3 flat declaration-unit C11/Rust/Go/Python/JavaScript/TypeScript/C++17 export; checked artifact, editable target modules, provenance; no dependencies, execution or proof",';new=b'"project_morph":"pinned typed DURPROJECT2/3 flat declaration-unit C11/Rust/Go/Python/JavaScript/TypeScript/C++17/Kotlin export; checked artifact, editable target modules, provenance; no dependencies, execution or proof",'
        assert previous.count(old)==1 and new not in previous
        previous=previous.replace(old,new,1)
        old=b'"project_morph_verify":"regenerate pinned typed C11/Rust/Go/Python/JavaScript/TypeScript/C++17 project; exact directory membership and bytes including metadata; read-only, no execution or proof",';new=b'"project_morph_verify":"regenerate pinned typed C11/Rust/Go/Python/JavaScript/TypeScript/C++17/Kotlin project; exact directory membership and bytes including metadata; read-only, no execution or proof",'
        assert previous.count(old)==1 and new not in previous
        previous=previous.replace(old,new,1)
    if allow_shadowed_scalar_loans_delta:
        old=b'"nonterminal_branch_loans":';new=b'"shadowed_scalar_loans":"extends scoped and branch scalar loan profiles with checked lexical shadowing of local owners or aliases; original initializer binding, no reference escapes or reference ABI","nonterminal_branch_loans":'
        assert previous.count(old)==1 and b'"shadowed_scalar_loans"' not in previous
        previous=previous.replace(old,new,1)
    known={'c','rust','python','go','javascript','cpp','typescript','java','wat','zig','swift','kotlin','csharp'}
    assert isinstance(names,list) and names and all(type(n) is str and n in known for n in names)
    assert len(names)==len(set(names))
    old=b'"export":'+json.dumps(names,separators=(',',':'),ensure_ascii=True).encode('ascii')
    assert previous.count(old)==1
    if new_export is None:return previous,names
    assert new_export in known and new_export not in names
    new=b'"export":'+json.dumps(names+[new_export],separators=(',',':'),ensure_ascii=True).encode('ascii')
    return previous.replace(old,new,1),names

def qualify(exe,other,ref,dotnet,archive,examples,allow_generic_two_scalar_delta=False,allow_generic_marker_delta=False,allow_js_import_delta=False,allow_static_trait_dispatch_delta=False,allow_java_import_delta=False,allow_two_trait_methods_delta=False,allow_parallel_jobs_delta=False,allow_ts_import_delta=False,allow_task_flow_delta=False,allow_project_morph_delta=False,allow_async_source_delta=False,allow_project_morph_verify_delta=False,allow_scalar_match_delta=False,allow_project_trinity_delta=False,allow_comptime_calls_delta=False,allow_project_go_delta=False,allow_local_standard_sums_delta=False,allow_go_trinity_delta=False,allow_lexical_blocks_delta=False,allow_project_source_import_delta=False,allow_checked_array_get_delta=False,allow_kotlin_import_delta=False,allow_guarded_dynamic_range_delta=False,allow_csharp_import_delta=False,allow_local_scalar_loans_delta=False,allow_swift_import_delta=False,allow_local_shared_reborrows_delta=False,allow_zig_import_delta=False,allow_scoped_scalar_loans_delta=False,allow_cpp_import_delta=False,allow_project_dependency_intent_delta=False,allow_terminal_branch_loans_delta=False,allow_wat_import_delta=False,allow_project_dependency_activation_delta=False,allow_project_source_import_rust_delta=False,allow_project_dependency_resolution_delta=False,reference_supports_csharp=False,new_export=None,allow_project_source_import_c_delta=False,allow_project_dependency_graph_resolution_delta=False,allow_project_python_delta=False,allow_project_dependency_graph_lock_delta=False,allow_project_python_trinity_delta=False,allow_package_metadata_delta=False,allow_python_project_source_import_delta=False,allow_registry_metadata_delta=False,allow_project_javascript_delta=False,allow_project_typescript_delta=False,allow_typescript_project_source_import_delta=False,allow_multi_static_traits_delta=False,allow_javascript_project_source_import_delta=False,allow_static_trait_defaults_delta=False,allow_generic_static_trait_delta=False,allow_project_cpp_delta=False,allow_project_cpp_trinity_delta=False,allow_generic_receiver_chains_delta=False,allow_cpp_project_source_import_delta=False,allow_nonterminal_branch_loans_delta=False,allow_project_kotlin_delta=False,allow_shadowed_scalar_loans_delta=False):
    counts=collections.Counter();rng=random.Random(53441)
    sdk=dotnet.parent;csc=sdk/'sdk/10.0.405/Roslyn/bincore/csc.dll'
    runtime=sdk/'shared/Microsoft.NETCore.App/10.0.16';refdir=sdk/'packs/Microsoft.NETCore.App.Ref/10.0.16/ref/net10.0'
    pins={archive:'503f51433c556f1e9c7dacfd2f30d0c77fa4a4d0d9fb0d80859255a15f7fd56f',dotnet:'288647045e707e5f1bdb1123049f41bbbe676431ecfbcd42fe9ae7a6ec4e9faf',csc:'0136e1d934fb500b2390b3ebf4aaaf0758fcb69fd9ffacd11cabaa3aa16e46b8',runtime/'libcoreclr.so':'c748a894a435e6665ede96cec5e25a4d1ab0be845adf74578ce93cf50c3934a3',runtime/'System.Private.CoreLib.dll':'cf83ea343eff6c46193cfc4dce02480338cb34a620e00e8d47452424d3ae52d8'}
    assert all(a.sha(f.read_bytes())==h for f,h in pins.items())
    assert subprocess.check_output([dotnet,'--version']).strip()==b'10.0.405'
    refs=sorted(refdir.glob('*.dll'));assert refs
    common=[dotnet,csc,'-nologo','-noconfig','-nostdlib+','-warnaserror+','-nullable:enable',*['-reference:'+str(f) for f in refs]]
    config={"runtimeOptions":{"tfm":"net10.0","framework":{"name":"Microsoft.NETCore.App","version":"10.0.16"}}}
    edge=[MIN,MIN+1,-9007199254740993,-64,-1,0,1,2,63,64,9007199254740993,MAX-1,MAX]
    pairs=list(itertools.product(edge,repeat=2))+[(rng.randint(MIN,MAX),rng.randint(MIN,MAX)) for _ in range(14)]
    # Independently sample all cross-profile cases; edge stress focuses trap ordering.
    rows=[(name,p) for p in pairs[::2] for name in ('blend','ordering','remshift','right')]
    rows += [(name,(flag,*p)) for p in pairs[::3] for flag in (False,True) for name in ('guarded','guardor','choose')]
    rows += [('mixed',(x,f)) for x,f in itertools.product(edge,(False,True))]+[('main',())]
    with tempfile.TemporaryDirectory() as d:
        wd=Path(d)
        def typed(b,*args,reject=False):return checked_invoke([b,'typed',*args],wd,reject=reject)
        previous=typed(ref,'capabilities')
        if reference_supports_csharp:
            expected,old_targets=exact_capability_append(previous,new_export,allow_generic_two_scalar_delta,allow_generic_marker_delta,allow_js_import_delta,allow_static_trait_dispatch_delta,allow_java_import_delta,allow_two_trait_methods_delta,allow_parallel_jobs_delta,allow_ts_import_delta,allow_task_flow_delta,allow_project_morph_delta,allow_async_source_delta,allow_project_morph_verify_delta,allow_scalar_match_delta,allow_project_trinity_delta,allow_comptime_calls_delta,allow_project_go_delta,allow_local_standard_sums_delta,allow_go_trinity_delta,allow_lexical_blocks_delta,allow_project_source_import_delta,allow_checked_array_get_delta,allow_kotlin_import_delta,allow_guarded_dynamic_range_delta,allow_csharp_import_delta,allow_local_scalar_loans_delta,allow_swift_import_delta,allow_local_shared_reborrows_delta,allow_zig_import_delta,allow_scoped_scalar_loans_delta,allow_cpp_import_delta,allow_project_dependency_intent_delta,allow_terminal_branch_loans_delta,allow_wat_import_delta,allow_project_dependency_activation_delta,allow_project_source_import_rust_delta,allow_project_dependency_resolution_delta,allow_project_source_import_c_delta=allow_project_source_import_c_delta,allow_project_dependency_graph_resolution_delta=allow_project_dependency_graph_resolution_delta,allow_project_python_delta=allow_project_python_delta,allow_project_dependency_graph_lock_delta=allow_project_dependency_graph_lock_delta,allow_project_python_trinity_delta=allow_project_python_trinity_delta,allow_package_metadata_delta=allow_package_metadata_delta,allow_python_project_source_import_delta=allow_python_project_source_import_delta,allow_registry_metadata_delta=allow_registry_metadata_delta,allow_project_javascript_delta=allow_project_javascript_delta,allow_project_typescript_delta=allow_project_typescript_delta,allow_typescript_project_source_import_delta=allow_typescript_project_source_import_delta,allow_multi_static_traits_delta=allow_multi_static_traits_delta,allow_javascript_project_source_import_delta=allow_javascript_project_source_import_delta,allow_static_trait_defaults_delta=allow_static_trait_defaults_delta,allow_generic_static_trait_delta=allow_generic_static_trait_delta,allow_project_cpp_delta=allow_project_cpp_delta,allow_project_cpp_trinity_delta=allow_project_cpp_trinity_delta,allow_generic_receiver_chains_delta=allow_generic_receiver_chains_delta,allow_cpp_project_source_import_delta=allow_cpp_project_source_import_delta,allow_nonterminal_branch_loans_delta=allow_nonterminal_branch_loans_delta,allow_project_kotlin_delta=allow_project_kotlin_delta,allow_shadowed_scalar_loans_delta=allow_shadowed_scalar_loans_delta)
            assert 'csharp' in old_targets
        else:
            assert new_export is None
            expected,old_targets=exact_capability_append(previous,'csharp',allow_generic_two_scalar_delta,allow_generic_marker_delta,allow_js_import_delta,allow_static_trait_dispatch_delta,allow_java_import_delta,allow_two_trait_methods_delta,allow_parallel_jobs_delta,allow_ts_import_delta,allow_task_flow_delta,allow_project_morph_delta,allow_async_source_delta,allow_project_morph_verify_delta,allow_scalar_match_delta,allow_project_trinity_delta,allow_comptime_calls_delta,allow_project_go_delta,allow_local_standard_sums_delta,allow_go_trinity_delta,allow_lexical_blocks_delta,allow_project_source_import_delta,allow_checked_array_get_delta,allow_kotlin_import_delta,allow_guarded_dynamic_range_delta,allow_csharp_import_delta,allow_local_scalar_loans_delta,allow_swift_import_delta,allow_local_shared_reborrows_delta,allow_zig_import_delta,allow_scoped_scalar_loans_delta,allow_cpp_import_delta,allow_project_dependency_intent_delta,allow_terminal_branch_loans_delta,allow_wat_import_delta,allow_project_dependency_activation_delta,allow_project_source_import_rust_delta,allow_project_dependency_resolution_delta,allow_project_source_import_c_delta=allow_project_source_import_c_delta,allow_project_dependency_graph_resolution_delta=allow_project_dependency_graph_resolution_delta,allow_project_python_delta=allow_project_python_delta,allow_project_dependency_graph_lock_delta=allow_project_dependency_graph_lock_delta,allow_project_python_trinity_delta=allow_project_python_trinity_delta,allow_package_metadata_delta=allow_package_metadata_delta,allow_python_project_source_import_delta=allow_python_project_source_import_delta,allow_registry_metadata_delta=allow_registry_metadata_delta,allow_project_javascript_delta=allow_project_javascript_delta,allow_project_typescript_delta=allow_project_typescript_delta,allow_typescript_project_source_import_delta=allow_typescript_project_source_import_delta,allow_multi_static_traits_delta=allow_multi_static_traits_delta,allow_javascript_project_source_import_delta=allow_javascript_project_source_import_delta,allow_static_trait_defaults_delta=allow_static_trait_defaults_delta,allow_generic_static_trait_delta=allow_generic_static_trait_delta,allow_project_cpp_delta=allow_project_cpp_delta,allow_project_cpp_trinity_delta=allow_project_cpp_trinity_delta,allow_generic_receiver_chains_delta=allow_generic_receiver_chains_delta,allow_cpp_project_source_import_delta=allow_cpp_project_source_import_delta,allow_nonterminal_branch_loans_delta=allow_nonterminal_branch_loans_delta,allow_project_kotlin_delta=allow_project_kotlin_delta,allow_shadowed_scalar_loans_delta=allow_shadowed_scalar_loans_delta)
        assert typed(exe,'capabilities')==expected
        assert typed(other,'capabilities')==typed(exe,'capabilities')
        assert checked_invoke([ref,'capabilities'],wd)==checked_invoke([exe,'capabilities'],wd)
        counts['capabilities_exact_except_new_export']+=1
        for p in sorted(examples.glob('typed*.dur')):
            old=subprocess.run([ref,'typed','ir',p],capture_output=True,timeout=30)
            if old.returncode:continue
            assert typed(exe,'ir',p)==old.stdout;counts['prior_wire_exact']+=1
            for lang in old_targets:
                before=typed(ref,'convert',p,'--to',lang)
                after=before
                assert typed(exe,'convert',p,'--to',lang)==after
                counts['prior_exports_exact' if after==before else 'prior_js_expected_wrapper_delta']+=1
        for mut in (False,True):
            root=wd/str(mut);root.mkdir();src=root/'source.dur';src.write_text(SOURCE.replace('return (a^b)&-1','return (a|b)&-1') if mut else SOURCE)
            wire=root/'source.durir';wire.write_bytes(typed(exe,'ir',src));assert typed(ref,'ir',src)==wire.read_bytes()
            js=root/'DurProgram.cs';js.write_bytes(typed(exe,'convert',wire,'--to','csharp'))
            for binary in (exe,other):
                for f in (src,wire):
                    for alias in ('cs','csharp'):
                        assert typed(binary,'convert',f,'--to',alias)==js.read_bytes();counts['deterministic_same_export']+=1
            recovered=root/'recovered.dur';recovered.write_bytes(typed(exe,'recover',wire));assert a.structural(typed(exe,'ir',recovered))==a.structural(wire.read_bytes())
            def compile_exe(out,source_files,main=None,opt='+'):
                out.with_suffix('.runtimeconfig.json').write_text(json.dumps(config))
                args=[*common,'-target:exe','-optimize'+opt,'-out:'+str(out),*(['-main:'+main] if main else []),*source_files]
                checked_invoke(args,root)
            standalone=root/'DurProgram.dll';compile_exe(standalone,[js])
            assert checked_invoke([dotnet,standalone],root)==b'42\n'
            bad=root/'Bad.cs'
            bad.write_text('public static class Bad { public static int Main(){int n=0;'+''.join('try { '+e+'; return 1; } catch(System.ArgumentException){n++;}' for e in BAD_RUNTIME)+'return n=='+str(len(BAD_RUNTIME))+'?0:2;}}')
            badout=root/'Bad.dll';compile_exe(badout,[js,bad],'Bad')
            assert checked_invoke([dotnet,badout],root)==b'';counts['exact_runtime_argument_refusal']+=len(BAD_RUNTIME)
            for i,e in enumerate(BAD_COMPILE):
                bad.write_text('public static class Bad {public static void Test(){'+e+'}}')
                dest=root/f'No{i}.dll';failed=subprocess.run([*common,'-target:library','-out:'+str(dest),js,bad],capture_output=True,timeout=60)
                assert failed.returncode!=0 and not dest.exists() and b'error CS' in failed.stdout+failed.stderr,(failed.stdout,failed.stderr)
                counts['boundary_compile_fail']+=1
            (root/'Driver.cs').write_text(driver(rows))
            wants=[oracle(name,ar,mut) for name,ar in rows];baseline=[oracle(name,ar,False) for name,ar in rows]
            delta=sum(not a.same(x,y) for x,y in zip(wants,baseline));assert (delta>0)==mut
            def check(label,actual):
                assert len(actual)==len(wants) and all(a.same(x,y) for x,y in zip(actual,wants)),(label,[(x,y) for x,y in zip(actual,wants) if not a.same(x,y)][:10])
                counts[('mutant_' if mut else 'original_')+label]+=len(wants)
                if mut:counts['expected_changes']+=delta
            for opt in ('+','-'):
                native=root/('Driver'+opt+'.dll');compile_exe(native,[js,root/'Driver.cs'],'Driver',opt)
                check('csharp_opt'+opt,[parse(v) for v in checked_invoke([dotnet,native],root).decode().splitlines()])
            # exact source/wire/recovered VM and original reference VM as independent oracle check
            for b,f in ((exe,src),(exe,wire),(exe,recovered),(ref,src)):
                check('vm',[a.value(a.vm(b,f,a.Case(n,ar,w))) for (n,ar),w in zip(rows,wants)])
            for language in ('cs','csharp'):
                for mode in ('import-source','import'):
                    dest=root/'bad.dur';args=[mode,js,'--from',language,*(['--ir',wire] if mode=='import' else []),'--out',dest]
                    before=snap(root);typed(exe,*args,reject=True);assert before==snap(root);counts['no_write_import_refusal']+=1
            # Existing destination must not be overwritten; old export intentionally refuses.
            before=snap(root);typed(exe,'convert',wire,'--to','csharp','--out',js,reject=True);assert before==snap(root);counts['no_clobber']+=1
            if reference_supports_csharp:
                assert typed(ref,'convert',wire,'--to','csharp')==js.read_bytes();counts['prior_csharp_exact']+=1
            else:
                typed(ref,'convert',wire,'--to','csharp','--out',root/'old.cs',reject=True);assert not (root/'old.cs').exists();counts['old_target_refused']+=1
        if allow_generic_two_scalar_delta:
            generic_root=wd/'two-scalar';generic_root.mkdir()
            g=generic_root/'generic.dur';g.write_text("A keep<A,B>(A a,B b){return a;} bool ready(){return keep::<bool,bool>(true,false);} int main(){if(ready()&&keep::<bool,int>(true,7)){return keep::<int,bool>(keep::<int,int>(42,1),false);}else{return 0;}}")
            absent=generic_root/'old.durir';typed(ref,'ir',g,'--out',absent,reject=True);assert not absent.exists();counts['prior_two_scalar_refusal']+=1
            g_ir=generic_root/'generic.durir';g_ir.write_bytes(typed(exe,'ir',g))
            assert a.value(a.vm(exe,g,a.Case('main',(),42)))==42
            assert a.value(a.vm(exe,g_ir,a.Case('main',(),42)))==42;counts['two_scalar_vm']+=2
            g_cs=generic_root/'DurProgram.cs';g_cs.write_bytes(typed(exe,'convert',g_ir,'--to','csharp'))
            assert typed(other,'convert',g,'--to','cs')==g_cs.read_bytes()
            for opt in ('+','-'):
                out=generic_root/('Generic'+opt+'.dll');out.with_suffix('.runtimeconfig.json').write_text(json.dumps(config))
                checked_invoke([*common,'-target:exe','-optimize'+opt,'-out:'+str(out),g_cs],generic_root)
                assert checked_invoke([dotnet,out],generic_root)==b'42\n';counts['two_scalar_native_csharp']+=1
    return {'candidate_sha256':a.sha(exe.read_bytes()),'dur_sha256':a.sha(other.read_bytes()),'reference_sha256':a.sha(ref.read_bytes()),'dotnet_sdk':'10.0.405','dotnet_runtime':'10.0.16','sdk_archive_sha256':pins[archive],'compiler_sha256':pins[csc],'counts':dict(counts),'proof':False,'unexpected':0}
if __name__=='__main__':
    p=argparse.ArgumentParser()
    for flag in ('dur','genesis','reference','report','dotnet','archive','examples-dir'):p.add_argument('--'+flag,type=Path,required=True)
    p.add_argument('--allow-generic-two-scalar-delta',action='store_true');p.add_argument('--allow-generic-marker-delta',action='store_true');p.add_argument('--allow-js-import-delta',action='store_true');p.add_argument('--reference-supports-csharp',action='store_true');p.add_argument('--new-export');p.add_argument('--allow-static-trait-dispatch-delta',action='store_true');p.add_argument('--allow-java-import-delta',action='store_true');p.add_argument('--allow-two-trait-methods-delta',action='store_true');p.add_argument('--allow-parallel-jobs-delta',action='store_true');p.add_argument('--allow-ts-import-delta',action='store_true');p.add_argument('--allow-task-flow-delta',action='store_true');p.add_argument('--allow-project-morph-delta',action='store_true');p.add_argument('--allow-async-source-delta',action='store_true');p.add_argument('--allow-project-morph-verify-delta',action='store_true');p.add_argument('--allow-scalar-match-delta',action='store_true');p.add_argument('--allow-project-trinity-delta',action='store_true');p.add_argument('--allow-comptime-calls-delta',action='store_true');p.add_argument('--allow-project-go-delta',action='store_true');p.add_argument('--allow-local-standard-sums-delta',action='store_true');p.add_argument('--allow-go-trinity-delta',action='store_true');p.add_argument('--allow-lexical-blocks-delta',action='store_true');p.add_argument('--allow-project-source-import-delta',action='store_true');p.add_argument('--allow-checked-array-get-delta',action='store_true');p.add_argument('--allow-kotlin-import-delta',action='store_true');p.add_argument('--allow-guarded-dynamic-range-delta',action='store_true');p.add_argument('--allow-csharp-import-delta',action='store_true');p.add_argument('--allow-local-scalar-loans-delta',action='store_true');p.add_argument('--allow-swift-import-delta',action='store_true');p.add_argument('--allow-local-shared-reborrows-delta',action='store_true');p.add_argument('--allow-zig-import-delta',action='store_true');p.add_argument('--allow-scoped-scalar-loans-delta',action='store_true');p.add_argument('--allow-cpp-import-delta',action='store_true');p.add_argument('--allow-project-dependency-intent-delta',action='store_true');p.add_argument('--allow-terminal-branch-loans-delta',action='store_true');p.add_argument('--allow-wat-import-delta',action='store_true');p.add_argument('--allow-project-dependency-activation-delta',action='store_true');p.add_argument('--allow-project-source-import-rust-delta',action='store_true');p.add_argument('--allow-project-dependency-resolution-delta',action='store_true');p.add_argument('--allow-project-source-import-c-delta',action='store_true');p.add_argument('--allow-project-dependency-graph-resolution-delta',action='store_true');p.add_argument('--allow-project-python-delta',action='store_true');p.add_argument('--allow-project-dependency-graph-lock-delta',action='store_true');p.add_argument("--allow-project-python-trinity-delta",action="store_true");p.add_argument("--allow-package-metadata-delta",action="store_true");p.add_argument("--allow-python-project-source-import-delta",action="store_true");p.add_argument("--allow-registry-metadata-delta",action="store_true");p.add_argument("--allow-project-javascript-delta",action="store_true");p.add_argument("--allow-project-typescript-delta",action="store_true");p.add_argument("--allow-typescript-project-source-import-delta",action="store_true");p.add_argument("--allow-multi-static-traits-delta",action="store_true");p.add_argument("--allow-javascript-project-source-import-delta",action="store_true");p.add_argument("--allow-static-trait-defaults-delta",action="store_true");p.add_argument("--allow-generic-static-trait-delta",action="store_true");p.add_argument("--allow-project-cpp-delta",action="store_true");p.add_argument("--allow-project-cpp-trinity-delta",action="store_true");p.add_argument("--allow-generic-receiver-chains-delta",action="store_true");p.add_argument("--allow-cpp-project-source-import-delta",action="store_true");p.add_argument("--allow-nonterminal-branch-loans-delta",action="store_true");p.add_argument("--allow-project-kotlin-delta",action="store_true");p.add_argument("--allow-shadowed-scalar-loans-delta",action="store_true");u=p.parse_args();u.report.write_text(json.dumps(qualify(u.genesis.resolve(),u.dur.resolve(),u.reference.resolve(),u.dotnet.resolve(),u.archive.resolve(),u.examples_dir.resolve(),u.allow_generic_two_scalar_delta,u.allow_generic_marker_delta,u.allow_js_import_delta,u.allow_static_trait_dispatch_delta,u.allow_java_import_delta,u.allow_two_trait_methods_delta,u.allow_parallel_jobs_delta,u.allow_ts_import_delta,u.allow_task_flow_delta,u.allow_project_morph_delta,u.allow_async_source_delta,u.allow_project_morph_verify_delta,u.allow_scalar_match_delta,u.allow_project_trinity_delta,u.allow_comptime_calls_delta,u.allow_project_go_delta,u.allow_local_standard_sums_delta,u.allow_go_trinity_delta,u.allow_lexical_blocks_delta,u.allow_project_source_import_delta,u.allow_checked_array_get_delta,u.allow_kotlin_import_delta,u.allow_guarded_dynamic_range_delta,u.allow_csharp_import_delta,u.allow_local_scalar_loans_delta,u.allow_swift_import_delta,u.allow_local_shared_reborrows_delta,u.allow_zig_import_delta,u.allow_scoped_scalar_loans_delta,u.allow_cpp_import_delta,u.allow_project_dependency_intent_delta,u.allow_terminal_branch_loans_delta,u.allow_wat_import_delta,u.allow_project_dependency_activation_delta,u.allow_project_source_import_rust_delta,u.allow_project_dependency_resolution_delta,u.reference_supports_csharp,u.new_export,u.allow_project_source_import_c_delta,u.allow_project_dependency_graph_resolution_delta,u.allow_project_python_delta,u.allow_project_dependency_graph_lock_delta,allow_project_python_trinity_delta=u.allow_project_python_trinity_delta,allow_package_metadata_delta=u.allow_package_metadata_delta,allow_python_project_source_import_delta=u.allow_python_project_source_import_delta,allow_registry_metadata_delta=u.allow_registry_metadata_delta,allow_project_javascript_delta=u.allow_project_javascript_delta,allow_project_typescript_delta=u.allow_project_typescript_delta,allow_typescript_project_source_import_delta=u.allow_typescript_project_source_import_delta,allow_multi_static_traits_delta=u.allow_multi_static_traits_delta,allow_javascript_project_source_import_delta=u.allow_javascript_project_source_import_delta,allow_static_trait_defaults_delta=u.allow_static_trait_defaults_delta,allow_generic_static_trait_delta=u.allow_generic_static_trait_delta,allow_project_cpp_delta=u.allow_project_cpp_delta,allow_project_cpp_trinity_delta=u.allow_project_cpp_trinity_delta,allow_generic_receiver_chains_delta=u.allow_generic_receiver_chains_delta,allow_cpp_project_source_import_delta=u.allow_cpp_project_source_import_delta,allow_nonterminal_branch_loans_delta=u.allow_nonterminal_branch_loans_delta,allow_project_kotlin_delta=u.allow_project_kotlin_delta,allow_shadowed_scalar_loans_delta=u.allow_shadowed_scalar_loans_delta),indent=2)+'\n')
