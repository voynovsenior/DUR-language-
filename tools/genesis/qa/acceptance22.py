#!/usr/bin/env python3
"""Independent typed source-only importer differential/negative qualification.

Only trusted self-authored foreign source is compiled. Unsupported candidates
are sent to the importer only, not executed. No general translation proof.
"""
from __future__ import annotations

import argparse
import collections
import hashlib
import itertools
import json
from pathlib import Path
import subprocess
import tempfile

MIN = -(1 << 63)
MAX = (1 << 63) - 1
BOOL = (False, True)
EDGES = (MIN, MIN + 1, -2, -1, 0, 1, 2, MAX - 1, MAX)


C_BOOL = '''#include <stdbool.h>
bool flip(bool a){return !a;}
bool equal(bool a,bool b){return a==b;}
bool neq(bool a,bool b){return a!=b;}
bool chain(bool a,bool b,bool c){return (a==b)==c;}
bool comb(bool a,bool b,bool c){return equal(flip(a),neq(b,c));}
bool pick(bool a,bool b,bool c){if(c){return a;}else{return b;}}
bool consts(bool a){const bool x=flip(a);const bool y=equal(x,true);return y!=false;}
bool nested(bool a,bool b,bool c,bool d){if(a){if(b){return c==d;}else{return !c;}}else{if(c){return b!=d;}else{return false;}}}
int main(void){if(comb(true,false,true)){return 42;}else{return 17;}}
'''
C_NATIVE = '''_Bool flip(_Bool a){return !a;}
_Bool equal(_Bool a,_Bool b){return a==b;}
_Bool neq(_Bool a,_Bool b){return a!=b;}
_Bool chain(_Bool a,_Bool b,_Bool c){return (a==b)==c;}
_Bool comb(_Bool a,_Bool b,_Bool c){return equal(flip(a),neq(b,c));}
_Bool pick(_Bool a,_Bool b,_Bool c){if(c){return a;}else{return b;}}
_Bool consts(_Bool a){const _Bool x=flip(a);const _Bool y=equal(x,x);return y!=a;}
_Bool nested(_Bool a,_Bool b,_Bool c,_Bool d){if(a){if(b){return c==d;}else{return !c;}}else{if(c){return b!=d;}else{return c;}}}
int main(void){return 0;}
'''
RUST = '''fn flip(a:bool)->bool{!a}
fn equal(a:bool,b:bool)->bool{return a==b;}
fn neq(a:bool,b:bool)->bool{a!=b}
fn chain(a:bool,b:bool,c:bool)->bool{(a==b)==c}
fn comb(a:bool,b:bool,c:bool)->bool{equal(flip(a),neq(b,c))}
fn pick(a:bool,b:bool,c:bool)->bool{if c {a}else{b}}
fn consts(a:bool)->bool{let x:bool=flip(a);let y:bool=equal(x,true);y!=false}
fn nested(a:bool,b:bool,c:bool,d:bool)->bool{if a {if b {c==d}else{!c}}else{if c {b!=d}else{false}}}
fn ieq(a:i64,b:i64)->bool{a==b}
fn ineq(a:i64,b:i64)->bool{a!=b}
fn ipick(a:i64,b:i64,c:bool)->i64{if c {a}else{b}}
fn signed(a:bool)->i64{let x:i64=-9223372036854775808i64; if a {x}else{9223372036854775807i64}}
fn main()->i64{if comb(true,false,true){42i64}else{17i64}}
'''


def same(a,b):
    return type(a) is type(b) and a == b


def oracle(name, args, dialect, mutant=False):
    # Independent truth reference; native code is neither parsed nor evaluated here.
    if name == 'flip': return args[0] if mutant else not args[0]
    if name in ('equal','ieq'): return args[0]==args[1]
    if name in ('neq','ineq'): return args[0]!=args[1]
    if name == 'chain':
        a,b,c=args
        return (a==b)==c
    if name == 'comb':
        a,b,c=args
        return (a if mutant else not a)==(b!=c)
    if name in ('pick','ipick'):
        a,b,c=args
        return a if c else b
    if name == 'consts':
        a,=args
        return not a if dialect=='c-native' or not mutant else a
    if name == 'nested':
        a,b,c,d=args
        return (c==d if b else not c) if a else (b!=d if c else False)
    if name == 'signed': return MIN if args[0] else MAX
    if name == 'main': return 0 if dialect=='c-native' else (42 if mutant else 17)
    raise ValueError(name)


def cases(dialect):
    signatures={'flip':(BOOL,), 'equal':(BOOL,BOOL),'neq':(BOOL,BOOL),
                'chain':(BOOL,BOOL,BOOL),'comb':(BOOL,BOOL,BOOL),'pick':(BOOL,BOOL,BOOL),'consts':(BOOL,),
                'nested':(BOOL,)*4,'main':()}
    if dialect=='rust':
        signatures.update(ieq=(EDGES,EDGES),ineq=(EDGES,EDGES),ipick=(EDGES,EDGES,BOOL),signed=(BOOL,))
    return [(name,args,oracle(name,args,dialect)) for name,domains in signatures.items()
            for args in itertools.product(*domains)]


def mutated(source, dialect):
    old='fn flip(a:bool)->bool{!a}' if dialect=='rust' else ('_Bool flip(_Bool a){return !a;}' if dialect=='c-native' else 'bool flip(bool a){return !a;}')
    new=old.replace('!a','a')
    if source.count(old)!=1: raise ValueError('mutation marker missing')
    return source.replace(old,new,1)


def sha(data): return hashlib.sha256(data).hexdigest()


def structural(raw):
    return [b' '.join(x.split()[:2]+x.split()[4:]) if x.startswith(b'fn ') else x for x in raw.splitlines()]


def arg(v): return str(v).lower()


def value(report):
    if report.get('profile')!='genesis-typed-vm-v1' or report.get('outcome')!='returned':
        raise ValueError(f'not a successful typed VM return: {report}')
    cell=report.get('value')
    if isinstance(cell,dict) and set(cell)=={'bool'} and type(cell['bool']) is bool: return cell['bool']
    if isinstance(cell,dict) and set(cell)=={'int'} and type(cell['int']) is str:
        n=int(cell['int'])
        if MIN<=n<=MAX and str(n)==cell['int']: return n
    raise ValueError(f'invalid typed cell: {cell}')


def invoke(argv,cwd,*,reject=False):
    p=subprocess.run([str(x) for x in argv],cwd=cwd,capture_output=True,timeout=60)
    if reject:
        if p.returncode==0 or p.stdout or not p.stderr:
            raise AssertionError(f'expected clean rejection {argv}: {p.returncode} {p.stdout[:300]!r} {p.stderr[:500]!r}')
        return p.stderr
    if p.returncode or p.stderr:
        raise AssertionError(f'{argv}: {p.returncode} {p.stdout[:300]!r} {p.stderr[:1000]!r}')
    return p.stdout


def native_source(source, dialect, rows):
    # Rename only main declaration because a Rust ->i64 main fragment is not a
    # standalone Rust executable. All foreign function bodies and types unchanged.
    marker='fn main()->i64' if dialect=='rust' else 'int main(void)'
    replacement='fn foreign_entry()->i64' if dialect=='rust' else 'int foreign_entry(void)'
    if source.count(marker)!=1: raise ValueError('unexpected original entry declaration')
    body=source.replace(marker,replacement,1)
    if dialect=='rust':
        body+='\nfn main(){\n'
    else:
        body+='\n#include <stdio.h>\nint main(void){\n'
    for name,args,want in rows:
        target='foreign_entry' if name=='main' else name
        if dialect=='rust':
            args_text=','.join(str(v).lower() if type(v) is bool else ('i64::MIN' if v==MIN else f'{v}i64') for v in args)
            body+=f'println!("{{}}",{target}({args_text}));\n'
        else:
            args_text=','.join(f'(_Bool){int(v)}' for v in args)
            call=f'{target}({args_text})'
            body+=f'puts({call}?"true":"false");\n' if type(want) is bool else f'printf("%d\\n",{call});\n'
    body+='}\n' if dialect=='rust' else 'return 0;}\n'
    return body


def native_observations(root,source,dialect,rows,cc,rustc):
    name='native.rs' if dialect=='rust' else 'native.c'
    src=root/name;src.write_text(native_source(source,dialect,rows),encoding='ascii')
    exe=root/'native-run'
    cmd=[rustc,'-C','overflow-checks=yes',src,'-o',exe] if dialect=='rust' else [cc,'-std=c11','-Wall','-Wextra','-Werror','-fsanitize=undefined','-fno-sanitize-recover=all',src,'-o',exe]
    invoke(cmd,root)
    lines=invoke([exe],root).decode('ascii').splitlines()
    if len(lines)!=len(rows): raise AssertionError('native row count differs')
    values=[]
    for line,(_,_,want) in zip(lines,rows):
        if type(want) is bool:
            if line not in ('true','false'): raise AssertionError(f'non-Boolean native return {line!r}')
            values.append(line=='true')
        else:
            i=int(line)
            if str(i)!=line or not MIN<=i<=MAX: raise AssertionError(f'noncanonical native integer {line!r}')
            values.append(i)
    return values

# Refusal corpus does not execute rejected candidates. Some are legal foreign
# code but outside the bounded importer profile; others intentionally invalid.
C_BAD = [
    ('integer_truthiness','bool f(bool x){return 1;}'),
    ('integer_equality','bool f(bool x){return 1==1;}'),
    ('mixed_equality','bool f(bool x){return x==1;}'),
    ('arithmetic','bool f(bool x){return x+1;}'),
    ('bitwise','bool f(bool x,bool y){return x&y;}'),
    ('lazy_local','bool f(bool x,bool y){const bool z=x&&y;return z;}'),
    ('lazy_equality','bool f(bool x,bool y){return (x||y)==true;}'),
    ('ordered_comparison','bool f(bool x,bool y){return x<y;}'),
    ('cast','bool f(bool x){return (_Bool)1;}'),
    ('assignment','bool f(bool x){x=false;return x;}'),
    ('mutable_local','bool f(bool x){bool y=x;return y;}'),
    ('shadow','bool f(bool x){const bool x=true;return x;}'),
    ('self_initialization','bool f(bool x){const bool y=y;return y;}'),
    ('reserved_identifier','bool _Hidden(bool x){return x;}'),
    ('reserved_double_underscore','bool f__impl(bool x){return x;}'),
    ('line_splice','bool f(bool x){return x' + chr(92) + chr(10) + ';}'),
    ('trigraph','bool f(bool x)??<return x;??>'),
    ('pointer','bool f(bool *x){return *x;}'),
    ('external_call','bool f(bool x){return external(x);}'),
    ('forward_call','bool f(bool x){return g(x);} bool g(bool x){return x;}'),
    ('recursive_call','bool f(bool x){return f(x);}'),
    ('duplicate_function','bool f(bool x){return x;} bool f(bool y){return y;}'),
    ('wrong_arity','bool g(bool x){return x;} bool f(bool y){return g(y,y);}'),
    ('global_mutation','bool global; bool f(bool x){global=x;return global;}'),
    ('if_without_else','bool f(bool x){if(x){return true;}return false;}'),
    ('if_int_condition','bool f(bool x){if(2){return true;}else{return false;}}'),
    ('loop','bool f(bool x){while(x){return true;}return false;}'),
    ('ternary','bool f(bool x){return x?true:false;}'),
    ('int_helper','int f(int x){return x;}'),
    ('macro','#define F(x) x\nbool f(bool x){return F(x);}'),
    ('include','#include <stdio.h>\nbool f(bool x){return x;}'),
    ('volatile','bool f(volatile bool x){return x;}'),
    ('inline_asm','bool f(bool x){asm("nop");return x;}'),
    ('chained_equality','bool f(bool x,bool y,bool z){return x==y==z;}'),
    ('reserved_library_name','bool malloc(bool x){return x;}'),
    ('reserved_prefix','bool str_bad(bool x){return x;}'),
]
C_BAD_MAIN=[('main_negative','int main(void){return -1;}'),
            ('main_too_wide','int main(void){return 32768;}'),
            ('main_parameter','int main(int x){return 0;}'),
            ('main_bool','bool main(void){return false;}'),
            ('main_wrong_scalar','int main(void){return true;}'),
            ('missing_main','bool f(bool x){return x;}')]
RUST_BAD = [
    ('implicit_return_conversion','fn f(a:bool)->i64{a}'),
    ('mixed_equality','fn f(a:bool)->bool{a==1i64}'),
    ('integer_not','fn f(a:i64)->i64{!a}'),
    ('arithmetic','fn f(a:i64,b:i64)->i64{a+b}'),
    ('ordered_comparison','fn f(a:i64,b:i64)->bool{a<b}'),
    ('lazy_local','fn f(a:bool,b:bool)->bool{let v:bool=a&&b;v}'),
    ('lazy_equality','fn f(a:bool,b:bool)->bool{(a||b)==true}'),
    ('bitwise','fn f(a:bool,b:bool)->bool{a&b}'),
    ('cast','fn f(a:bool)->i64{a as i64}'),
    ('suffixless','fn f()->i64{42}'),
    ('wrong_suffix','fn f()->i64{42i32}'),
    ('overflow_literal','fn f()->i64{9223372036854775808i64}'),
    ('underflow_literal','fn f()->i64{-9223372036854775809i64}'),
    ('mutable_local','fn f(a:bool)->bool{let mut x:bool=a;x=false;x}'),
    ('inferred_local','fn f(a:bool)->bool{let x=a;x}'),
    ('shadow','fn f(a:bool)->bool{let a:bool=false;a}'),
    ('self_initialization','fn f(a:bool)->bool{let x:bool=x;x}'),
    ('uninitialized_local','fn f(a:bool)->bool{let x:bool;x}'),
    ('pointer','fn f(a:&bool)->bool{*a}'),
    ('unsafe','unsafe fn f(a:bool)->bool{a}'),
    ('pub','pub fn f(a:bool)->bool{a}'),
    ('macro','fn f(a:bool)->bool{assert!(a);a}'),
    ('generic','fn f<T>(a:T)->T{a}'),
    ('method_call','fn f(a:i64)->i64{a.checked_abs().unwrap()}'),
    ('external_call','fn f(a:bool)->bool{external(a)}'),
    ('recursive','fn f(a:bool)->bool{f(a)}'),
    ('duplicate','fn f(a:bool)->bool{a} fn f(a:bool)->bool{a}'),
    ('chained_equality','fn f(a:bool,b:bool,c:bool)->bool{a==b==c}'),
    ('truthiness','fn f(a:i64)->bool{if a {true}else{false}}'),
    ('loop','fn f(a:bool)->bool{loop{if a{return true;}}}'),
    ('attribute','#[inline] fn f(a:bool)->bool{a}'),
    ('module','mod f { fn hidden()->bool{true} }'),
]
RUST_BAD_MAIN=[('main_bool','fn main()->bool{false}'),
               ('main_parameter','fn main(a:bool)->i64{0i64}'),
               ('missing_main','fn f(a:bool)->bool{a}')]


def exact_source_inventory(caps,js=False,java=False,ts=False,kotlin=False,csharp=False,swift=False,zig=False,cpp=False,wat=False,older_reference=False):
    if java and not js:raise AssertionError('Java source import was introduced after JavaScript')
    if ts and not java:raise AssertionError('TypeScript source import was introduced after Java')
    if kotlin and not ts:raise AssertionError('Kotlin source import was introduced after TypeScript')
    if csharp and not kotlin:raise AssertionError('C# source import was introduced after Kotlin')
    if swift and not csharp:raise AssertionError('Swift source import was introduced after C#')
    if zig and not swift:raise AssertionError('Zig source import was introduced after Swift')
    if cpp and not zig:raise AssertionError('C++ source import was introduced after Zig')
    if wat and not cpp:raise AssertionError('WAT source import was introduced after C++')
    expected=['c','rust','python','go']+(['javascript'] if js else [])+(['java'] if java else [])+(['typescript'] if ts else [])+(['kotlin'] if kotlin else [])+(['csharp'] if csharp else [])+(['swift'] if swift else [])+(['zig'] if zig else [])+(['cpp'] if cpp else [])+(['wat'] if wat else [])
    inventory=caps.get('source_import_languages',[])
    if older_reference and not js and not java:
        inventory_ok=inventory in (['c','rust'],expected)
    else:inventory_ok=inventory==expected
    js_description='canonical JSDoc bigint/boolean signatures and scalar locals; strict equality, bitwise, statically checked arithmetic, bounded root writes/joins; no coercion, arbitrary JS or metadata import'
    java_description='one public final class of public static primitive long/boolean methods; explicit locals, static checked L-suffixed arithmetic, signed bitwise, root scalar writes/joins; no Java objects, coercion or metadata import'
    ts_description='explicit bigint/boolean signatures and scalar locals; strict equality, bitwise, statically checked arithmetic, bounded root writes/joins; no coercion, arbitrary TypeScript or metadata import'
    kotlin_description='explicit Kotlin Long/Boolean top-level functions, scalar locals, statically checked L-suffixed arithmetic, signed infix bitwise, root scalar writes/joins; no coercion, shifts, arbitrary Kotlin or metadata import'
    csharp_description='explicit C# public static scalar methods in one static class, long/bool locals, statically checked L-suffixed arithmetic, signed bitwise, root scalar writes/joins; no coercion, shifts, arbitrary C# or metadata import'
    swift_description='explicit Swift Int64/Bool functions and locals, checked Int64 decimal literals/arithmetic, signed bitwise, root scalar writes/joins; no coercion, shifts, arbitrary Swift or metadata import'
    zig_description='explicit Zig pub fn i64/bool scalar functions, typed const/var locals, checked @as literals and arithmetic/@divTrunc/@rem, signed bitwise, root scalar writes/joins; no coercion, shifts, arbitrary Zig or metadata import'
    cpp_description='explicit C++17 namespace dur_source std::int64_t/bool scalar functions, typed root locals, checked brace literals/arithmetic, signed bitwise, root scalar writes/joins; no coercion, shifts, arbitrary C++ or metadata import'
    wat_description='explicit named exported flat WebAssembly text i64 stacks, read-only named parameters, prior scalar calls, signed bitwise and statically checked arithmetic/div/rem; no wrap, shifts, state, arbitrary WAT or metadata import'
    return (inventory_ok and (caps.get('source_import_javascript')==js_description if js else 'source_import_javascript' not in caps)
            and (caps.get('source_import_java')==java_description if java else 'source_import_java' not in caps)
            and (caps.get('source_import_typescript')==ts_description if ts else 'source_import_typescript' not in caps)
            and (caps.get('source_import_kotlin')==kotlin_description if kotlin else 'source_import_kotlin' not in caps)
            and (caps.get('source_import_csharp')==csharp_description if csharp else 'source_import_csharp' not in caps)
            and (caps.get('source_import_swift')==swift_description if swift else 'source_import_swift' not in caps)
            and (caps.get('source_import_zig')==zig_description if zig else 'source_import_zig' not in caps)
            and (caps.get('source_import_cpp')==cpp_description if cpp else 'source_import_cpp' not in caps)
            and (caps.get('source_import_wat')==wat_description if wat else 'source_import_wat' not in caps)
            and (caps.get('metadata_import')==['c','rust','python','go'] if js or java else True))


def qualify(binary,reference=None,cc='cc',rustc='rustc',baseline_only=False,candidate_supports_mutable_rust=False,reference_supports_mutable_rust=False,candidate_supports_js_import=False,candidate_supports_java_import=False,reference_supports_js_import=False,reference_supports_java_import=False,candidate_supports_ts_import=False,reference_supports_ts_import=False,candidate_supports_kotlin_import=False,reference_supports_kotlin_import=False,candidate_supports_csharp_import=False,reference_supports_csharp_import=False,candidate_supports_swift_import=False,reference_supports_swift_import=False,candidate_supports_zig_import=False,reference_supports_zig_import=False,candidate_supports_cpp_import=False,reference_supports_cpp_import=False,candidate_supports_wat_import=False,reference_supports_wat_import=False):
    counts=collections.Counter();routes={};binary=binary.resolve(strict=True)
    def check(ok,category,detail):
        if not ok: raise AssertionError(f'{category}: {detail}')
        counts[category]+=1
    with tempfile.TemporaryDirectory(prefix='dur-ir8-import-') as tmp:
        root=Path(tmp)
        def call(*args,exe=binary,reject=False):return invoke([exe,*args],root,reject=reject)
        def typed(*args,exe=binary,reject=False):return call('typed',*args,exe=exe,reject=reject)
        def vm(path,name,args):
            flags=['--function',name]
            for v in args: flags.extend(['--arg',arg(v)])
            return value(json.loads(typed('run',path,*flags)))
        if baseline_only:
            foreign=root/'baseline.c';foreign.write_text(C_BOOL,encoding='ascii')
            typed('import-source',foreign,'--from','c',reject=True)
            check(True,'baseline','typed import-source unavailable')
            return {'counts':dict(counts),'routes':routes,'binary_sha256':sha(binary.read_bytes()),'proof':False}
        caps=json.loads(typed('capabilities'))
        check(caps.get('source_import') is True and exact_source_inventory(caps,candidate_supports_js_import,candidate_supports_java_import,candidate_supports_ts_import,candidate_supports_kotlin_import,candidate_supports_csharp_import,candidate_supports_swift_import,candidate_supports_zig_import,candidate_supports_cpp_import,candidate_supports_wat_import) and caps.get('machine_certification') is False,'boundary','restricted typed source import capabilities, no certificate')
        baseline_caps=json.loads(typed('capabilities',exe=reference)) if reference else None
        if baseline_caps is not None:
            check(baseline_caps.get('source_import') in (True,False),'boundary','explicit baseline typed source importer capability')
            if baseline_caps.get('source_import') is True:check(exact_source_inventory(baseline_caps,reference_supports_js_import,reference_supports_java_import,reference_supports_ts_import,reference_supports_kotlin_import,reference_supports_csharp_import,reference_supports_swift_import,reference_supports_zig_import,reference_supports_cpp_import,reference_supports_wat_import,older_reference=True),'boundary','exact ordered baseline source import inventory')
            else:check(not reference_supports_js_import and not reference_supports_java_import and not reference_supports_ts_import and not reference_supports_kotlin_import and not reference_supports_csharp_import and not reference_supports_swift_import and not reference_supports_zig_import and not reference_supports_cpp_import and not reference_supports_wat_import,'boundary','no declared new import for pre-import reference')
        for dialect,original in [('c-bool',C_BOOL),('c-native',C_NATIVE),('rust',RUST)]:
            lang='rust' if dialect=='rust' else 'c'
            rows=cases(dialect)
            for mutation in (False,True):
                case_dir=root/(dialect+('-mutant' if mutation else '-positive'));case_dir.mkdir()
                source=mutated(original,dialect) if mutation else original
                foreign=case_dir/('foreign.rs' if lang=='rust' else 'foreign.c');foreign.write_text(source,encoding='ascii')
                source_bytes=foreign.read_bytes()
                expected=[oracle(n,a,dialect,mutation) for n,a,_ in rows]
                baseline=[v for _,_,v in rows]
                expected_diff={i for i,(a,b) in enumerate(zip(baseline,expected)) if not same(a,b)}
                imported=case_dir/'imported.dur'
                # Explicit output and stdout modes must produce the same bytes.
                text=typed('import-source',foreign,'--from',lang)
                typed('import-source',foreign,'--from',lang,'--out',imported)
                check(imported.read_bytes()==text and foreign.read_bytes()==source_bytes,'import','same bytes and original untouched')
                typed('import-source',foreign,'--from',lang,'--out',imported,reject=True)
                check(imported.read_bytes()==text,'import','no clobber')
                ir=case_dir/'imported.durir';ir.write_bytes(typed('ir',imported))
                if baseline_caps and baseline_caps.get('source_import') is True:
                    check(typed('import-source',foreign,'--from',lang,exe=reference)==text,'prior-typed','byte-identical previous source import')
                    check(typed('ir',imported,exe=reference)==ir.read_bytes(),'prior-typed','byte-identical previous typed IR8')
                check(ir.read_bytes().startswith(b'DURIR 8 i64-bool-checked\n'),'wire','canonical typed header')
                check(typed('ir',ir)==ir.read_bytes(),'wire','canonical typed roundtrip')
                restored=case_dir/'restored.dur';typed('recover',ir,'--out',restored)
                check(structural(typed('ir',restored))==structural(ir.read_bytes()),'recovery','exact IR8 structure ignoring only source spans')
                results={'native_original':native_observations(case_dir,source,dialect,rows,cc,rustc),
                         'imported_source':[vm(imported,n,a) for n,a,_ in rows],
                         'imported_ir':[vm(ir,n,a) for n,a,_ in rows],
                         'recovered_source':[vm(restored,n,a) for n,a,_ in rows]}
                route={}
                for name,values in results.items():
                    check(len(values)==len(rows),'count','same rows')
                    observed_diff={i for i,(a,b) in enumerate(zip(baseline,values)) if not same(a,b)}
                    wrong={i for i,(a,b) in enumerate(zip(expected,values)) if not same(a,b)}
                    check(not wrong and observed_diff==expected_diff,'equivalence',(dialect,mutation,name,sorted(wrong)[:10], sorted(observed_diff^expected_diff)[:10]))
                    route[name]={'tested':len(rows),'mismatches':len(observed_diff),'expected_mismatches':len(expected_diff),'unexpected':[]}
                routes[case_dir.name]=route
        # All refusal tests are importer-only. Rejected source is not executed.
        main_c='int main(void){return 0;}';main_rust='fn main()->i64{0i64}'
        failures=[('c',name,'#include <stdbool.h>\n'+body+'\n'+main_c) for name,body in C_BAD]
        failures.extend(('c',name,'#include <stdbool.h>\n'+body) for name,body in C_BAD_MAIN)
        failures.extend(('rust',name,body+'\n'+main_rust) for name,body in RUST_BAD)
        failures.extend(('rust',name,body) for name,body in RUST_BAD_MAIN)
        admitted_rust={'integer_not':('f',(42,),~42),'ordered_comparison':('f',(-1,42),True)}
        for lang,name,body in failures:
            src=root/('bad.rs' if lang=='rust' else 'bad.c');dest=root/'bad-output.dur';src.write_text(body,encoding='ascii')
            if candidate_supports_mutable_rust and lang=='rust' and name=='mutable_local':
                assert body == 'fn f(a:bool)->bool{let mut x:bool=a;x=false;x}\n'+main_rust
                new=typed('import-source',src,'--from',lang)
                admitted=root/'admitted-mut-rust.dur';admitted.write_bytes(new)
                ir=root/'admitted-mut-rust.durir';ir.write_bytes(typed('ir',admitted))
                check(typed('ir',ir)==ir.read_bytes(),'mutable-rust-wire','canonical IR')
                restored=root/'admitted-mut-rust-restored.dur';typed('recover',ir,'--out',restored)
                check(structural(typed('ir',restored))==structural(ir.read_bytes()),'mutable-rust-recovery','exact IR structure')
                if reference:
                    if reference_supports_mutable_rust:
                        check(new==typed('import-source',src,'--from',lang,exe=reference) and typed('ir',admitted,exe=reference)==ir.read_bytes(),'mutable-rust-prior','same prior admitted source/IR')
                    else:
                        typed('import-source',src,'--from',lang,exe=reference,reject=True);check(True,'mutable-rust-prior','prior refusal')
                rows=[('f',(True,),False),('f',(False,),False),('main',(),0)]
                for path in (admitted,ir,restored):
                    for fn,args,want in rows:check(same(vm(path,fn,args),want),'mutable-rust-vm',(fn,args))
                actual=native_observations(root,'#![allow(unused_assignments)]\n'+body,'rust',rows,cc,rustc)
                check(all(same(v,w) for v,(_,_,w) in zip(actual,rows)),'mutable-rust-native','actual Rust both Boolean inputs')
                continue
            if lang=='rust' and name in admitted_rust:
                # Explicit expansion: require new source import/VM/native
                # result and verify previous refusal or exact byte compatibility.
                fn,args,want=admitted_rust[name]
                new=typed('import-source',src,'--from',lang)
                if reference:
                    if baseline_caps.get('source_import_rust'):
                        check(new==typed('import-source',src,'--from',lang,exe=reference),'prior-expanded','same prior admitted Rust bytes')
                    else:
                        typed('import-source',src,'--from',lang,exe=reference,reject=True)
                admitted=root/'newly-admitted-rust.dur';admitted.write_bytes(new)
                check(same(vm(admitted,fn,args),want),'newly-admitted',(name,'vm'))
                actual=native_observations(root,body,'rust',[(fn,args,want),('main',(),0)],cc,rustc)
                check(same(actual[0],want) and same(actual[1],0),'newly-admitted',(name,'native'))
                continue
            typed('import-source',src,'--from',lang,'--out',dest,reject=True)
            check(not dest.exists() and src.read_text()==body,'refusal',(lang,name))
        # Distinguish typed and old lanes; compare actual legacy bytes/results
        # to exact pre-import reference when supplied, never infer from a flag.
        if reference:
            for lang, snippet in [('c','#include <stdint.h>\nint64_t square(int64_t x){return x*x;}\nint64_t main(void){return square(7);}\n'),
                                  ('rust','fn square(x:i64)->i64{x.checked_mul(x).unwrap()}\nfn main()->i64{square(7i64)}\n')]:
                legacy=root/('legacy.c' if lang=='c' else 'legacy.rs');legacy.write_text(snippet,encoding='ascii')
                old=call('import-source',legacy,'--from',lang,exe=reference)
                now=call('import-source',legacy,'--from',lang)
                check(old==now,'legacy','same old importer '+lang)
                orig=root/('legacy-'+lang+'.dur');orig.write_bytes(now)
                check(call('ir',orig)==call('ir',orig,exe=reference),'legacy','byte-identical legacy IR '+lang)
                out=call('run',orig)
                check(out==call('run',orig,exe=reference) and json.loads(out).get('value')=='49','legacy','byte-identical legacy VM '+lang)
        # No implicit typed import through old command route.
        sample=root/'typed.c';sample.write_text(C_BOOL,encoding='ascii')
        call('import-source',sample,'--from','c',reject=True)
        check(True,'boundary','legacy importer cannot reinterpret typed Bool')
        wrong_dest=root/'wrong-language.dur';before=sample.read_bytes()
        typed('import-source',sample,'--from','java','--out',wrong_dest,reject=True)
        check(not wrong_dest.exists() and sample.read_bytes()==before,'boundary','Java route refuses mismatched C suffix without writes')
        for lang,suffix,body,supported in [('javascript','.mjs','/** @returns {bigint} */ function main(){return 42n;}',candidate_supports_js_import),('java','.java','public final class Mini { public static long main(){return 42L;} }',candidate_supports_java_import),('typescript','.ts','function main():bigint{return 42n;}',candidate_supports_ts_import),('kotlin','.kt','fun main(): Long { return 42L; }',candidate_supports_kotlin_import),('csharp','.cs','public static class Mini { public static long main(){return 42L;} }',candidate_supports_csharp_import),('swift','.swift','func main() -> Int64 { return Int64(42); }',candidate_supports_swift_import),('zig','.zig','pub fn main() i64 { return @as(i64,42); }',candidate_supports_zig_import),('cpp','.cpp','#include <cstdint>\nnamespace dur_source { std::int64_t main(){return std::int64_t{42};} }',candidate_supports_cpp_import),('wat','.wat','(module (func $main (export "main") (result i64) i64.const 42))',candidate_supports_wat_import)]:
            probe=root/('Mini'+suffix);probe.write_text(body,encoding='ascii');output=root/('probe-'+lang+'.dur')
            typed('import-source',probe,'--from',lang,'--out',output,reject=not supported)
            check(probe.read_text()==body and output.exists()==supported,'boundary','explicit supported source-only '+lang)
            if supported:check(vm(output,'main',())==42,'boundary','actual typed source-only '+lang+' execution')
    return {'counts':dict(counts),'routes':routes,'binary_sha256':sha(binary.read_bytes()),
            'reference_sha256':sha(reference.read_bytes()) if reference else None,'proof':False}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--dur',type=Path,required=True);p.add_argument('--reference',type=Path)
    p.add_argument('--cc',default='cc');p.add_argument('--rustc',default='rustc')
    p.add_argument('--candidate-supports-mutable-rust',action='store_true');p.add_argument('--reference-supports-mutable-rust',action='store_true');p.add_argument('--baseline-only',action='store_true');p.add_argument('--report',type=Path)
    for side in ('candidate','reference'):
        for lang in ('js','java','ts','kotlin','csharp','swift','zig','cpp','wat'):p.add_argument('--'+side+'-supports-'+lang+'-import',action='store_true')
    a=p.parse_args();result=qualify(a.dur,a.reference.resolve(strict=True) if a.reference else None,a.cc,a.rustc,a.baseline_only,a.candidate_supports_mutable_rust,a.reference_supports_mutable_rust,a.candidate_supports_js_import,a.candidate_supports_java_import,a.reference_supports_js_import,a.reference_supports_java_import,a.candidate_supports_ts_import,a.reference_supports_ts_import,a.candidate_supports_kotlin_import,a.reference_supports_kotlin_import,a.candidate_supports_csharp_import,a.reference_supports_csharp_import,a.candidate_supports_swift_import,a.reference_supports_swift_import,a.candidate_supports_zig_import,a.reference_supports_zig_import,a.candidate_supports_cpp_import,a.reference_supports_cpp_import,a.candidate_supports_wat_import,a.reference_supports_wat_import)
    output=json.dumps(result,sort_keys=True,indent=2)+'\n'
    if a.report:
        with a.report.open('x') as file:file.write(output)
    print(output,end='')


if __name__=='__main__':main()
