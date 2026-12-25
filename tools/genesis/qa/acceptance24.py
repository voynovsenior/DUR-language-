#!/usr/bin/env python3
"""Independent typed Python/Go source-only import differential qualification.
Trusted hand-authored fixtures only; unsupported foreign source is never executed.
Finite observations, not a universal equivalence proof.
"""
from __future__ import annotations

import argparse
import collections
import hashlib
import itertools
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

MIN = -(1 << 63)
MAX = (1 << 63) - 1
BOOL = (False, True)
EDGES = (MIN, MIN + 1, -2, -1, 0, 1, 2, MAX - 1, MAX)


PYTHON='''def flip(a: bool) -> bool:
    return not a

def equal(a: bool, b: bool) -> bool:
    return a == b

def neq(a: bool, b: bool) -> bool:
    return a != b

def chain(a: bool, b: bool, c: bool) -> bool:
    return (a == b) == c

def both(a: bool, b: bool) -> bool:
    return a and b

def either(a: bool, b: bool) -> bool:
    return a or b

def combo(a: bool, b: bool, c: bool, d: bool) -> bool:
    return not (a and b) or (c and not d)

def xorish(a: bool, b: bool) -> bool:
    return (not a and b) or (a and not b)

def choosebool(a: bool, b: bool, c: bool) -> bool:
    if a and b:
        return c or flip(b)
    else:
        return not (b and c)

def precedence(a: bool, b: bool, c: bool) -> bool:
    return not a == b and c or a

def consts(a: bool) -> bool:
    x: bool = flip(a)
    y: bool = equal(x, True)
    return y != False

def cascade(a: bool, b: bool, c: bool) -> bool:
    return both(a, b) or c

def assoc(a: bool, b: bool, c: bool) -> bool:
    return a or b and c

def callflip(a: bool, b: bool) -> bool:
    return flip(a) and b

def multiline(a: bool, b: bool) -> bool:
    x: bool = a
    if x:
        return x and b
    else:
        return not b

def main() -> int:
    if flip(True):
        return 42
    else:
        return 17
'''

GO='''package main

func flip(a bool) bool { return !a }
func equal(a bool, b bool) bool { return a == b }
func neq(a bool, b bool) bool { return a != b }
func chain(a bool, b bool, c bool) bool { return (a == b) == c }
func both(a bool, b bool) bool { return a && b }
func either(a bool, b bool) bool { return a || b }
func combo(a bool, b bool, c bool, d bool) bool { return !(a && b) || (c && !d) }
func xorish(a bool, b bool) bool { return (!a && b) || (a && !b) }
func choosebool(a bool, b bool, c bool) bool { if a && b { return c || flip(b) } else { return !(b && c) } }
func precedence(a bool, b bool, c bool) bool { return !a == b && c || a }
func consts(a bool) bool { var x bool = flip(a); var y bool = equal(x, true); return y != false }
func cascade(a bool, b bool, c bool) bool { return both(a, b) || c }
func assoc(a bool, b bool, c bool) bool { return a || b && c }
func callflip(a bool, b bool) bool { return flip(a) && b }
func multiline(a bool, b bool) bool {
    var x bool = a
    if x {
        return x && b
    } else {
        return !b
    }
}
func main() int64 { if flip(true) { return 42 } else { return 17 } }
'''


def same(a,b):return type(a) is type(b) and a==b

def sha(data):return hashlib.sha256(data).hexdigest()

def oracle(name,args,language,mutant=False):
    if name=='flip':return args[0] if mutant else not args[0]
    if name in ('equal','ieq'):return args[0]==args[1]
    if name in ('neq','ineq'):return args[0]!=args[1]
    if name=='chain':a,b,c=args;return (a==b)==c
    if name=='both':return args[0] and args[1]
    if name=='either':return args[0] or args[1]
    if name=='combo':a,b,c,d=args;return not (a and b) or (c and not d)
    if name=='xorish':a,b=args;return a!=b
    if name=='choosebool':
        a,b,c=args
        return (c or (b if mutant else not b)) if a and b else not (b and c)
    if name=='precedence':
        a,b,c=args
        # Python `not a == b` binds to the comparison; Go `!a == b`
        # binds ! first. On exactly Bool operands these agree, but we
        # deliberately write each according to its native precedence.
        t=not (a==b) if language=='python' else ((not a)==b)
        return (t and c) or a
    if name=='consts':return args[0] if mutant else not args[0]
    if name=='cascade':a,b,c=args;return (a and b) or c
    if name=='assoc':a,b,c=args;return a or (b and c)
    if name=='callflip':a,b=args;return (a if mutant else not a) and b
    if name=='multiline':a,b=args;return (a and b) if a else not b
    if name=='main':return 42 if mutant else 17
    raise ValueError(name)


def cases(language):
    signatures={'flip':(BOOL,), 'equal':(BOOL,BOOL),'neq':(BOOL,BOOL),'chain':(BOOL,)*3,
                'both':(BOOL,BOOL),'either':(BOOL,BOOL),'combo':(BOOL,)*4,'xorish':(BOOL,BOOL),
                'choosebool':(BOOL,)*3,'precedence':(BOOL,)*3,'consts':(BOOL,),'cascade':(BOOL,)*3,
                'assoc':(BOOL,)*3,'callflip':(BOOL,BOOL),'multiline':(BOOL,BOOL),'main':()}
    return [(n,a,oracle(n,a,language)) for n,domains in signatures.items() for a in itertools.product(*domains)]


def mutated(source,language):
    old='return not a' if language=='python' else 'return !a'
    # First occurrence belongs to flip only; no other function body changed.
    if not source.startswith('def flip' if language=='python' else 'package main') or old not in source:
        raise ValueError('mutation marker missing')
    return source.replace(old,'return a',1)


def structural(raw):return [b' '.join(x.split()[:2]+x.split()[4:]) if x.startswith(b'fn ') else x for x in raw.splitlines()]


def invoke(argv,cwd,*,reject=False,env=None):
    p=subprocess.run([str(x) for x in argv],cwd=cwd,env=env,capture_output=True,timeout=180)
    if reject:
        if p.returncode==0 or p.stdout or not p.stderr:raise AssertionError(f'not clean refusal: {argv} {p.returncode} {p.stdout[:200]!r} {p.stderr[:500]!r}')
        return p.stderr
    if p.returncode or p.stderr:raise AssertionError(f'{argv}: {p.returncode} {p.stdout[:200]!r} {p.stderr[:1000]!r}')
    return p.stdout


def value(report):
    if report.get('profile')!='genesis-typed-vm-v1' or report.get('outcome')!='returned':raise ValueError(f'not returned typed VM {report}')
    cell=report['value']
    if set(cell)=={'bool'} and type(cell['bool']) is bool:return cell['bool']
    if set(cell)=={'int'} and type(cell['int']) is str:
        n=int(cell['int'])
        if MIN<=n<=MAX and str(n)==cell['int']:return n
    raise ValueError(f'bad typed cell {cell!r}')


def native_source(source,language,rows):
    if language=='python':
        body=source+'\nif __name__ == "__main__":\n'
        for name,args,want in rows:
            call=name+'('+','.join(repr(x) for x in args)+')'
            body+=f'    v = {call}\n    assert type(v) is {"bool" if type(want) is bool else "int"}\n    print(v)\n'
        return body
    # Keep package and all original function bodies/types; only rename the
    # fragment main (Go hosted main cannot return int64), and add driver import.
    marker='func main() int64'
    if not source.startswith('package main\n') or source.count(marker)!=1:raise ValueError('unexpected Go fragment')
    body=source.replace(marker,'func foreign_entry() int64',1).replace('package main\n','package main\nimport "fmt"\n',1)
    body+='\nfunc main(){\n'
    for name,args,want in rows:
        target='foreign_entry' if name=='main' else name
        literals=','.join(str(v).lower() if type(v) is bool else f'int64({v})' for v in args)
        body+=f'fmt.Println({target}({literals}))\n'
    return body+'}\n'


def native_observations(root,source,language,rows,go):
    src=root/('native.py' if language=='python' else 'native.go');src.write_text(native_source(source,language,rows),encoding='ascii')
    if language=='python':
        out=invoke([sys.executable,'-I',src],root)
    else:
        env=os.environ.copy()
        for k in ('GOOS','GOARCH','GOEXPERIMENT'):env.pop(k,None)
        env.update(GOTOOLCHAIN='local',GOENV='off',GOFLAGS='',GO111MODULE='off',GOWORK='off',GOPROXY='off',GOSUMDB='off',CGO_ENABLED='0',GOCACHE=str(root/'gocache'),GOPATH=str(root/'gopath'))
        exe=root/('native.exe' if os.name=='nt' else 'native-run');invoke([go,'build','-o',exe,src],root,env=env)
        out=invoke([exe],root,env=env)
    lines=out.decode('ascii').splitlines()
    if len(lines)!=len(rows):raise ValueError('native output count differs')
    vals=[]
    for line,(_,_,want) in zip(lines,rows):
        if type(want) is bool:
            if line.lower() not in ('true','false'):raise ValueError('native non-Bool output')
            vals.append(line.lower()=='true')
        else:
            n=int(line)
            if str(n)!=line or not MIN<=n<=MAX:raise ValueError('native non-i64 output')
            vals.append(n)
    return vals

# The rejection cases include legal but unsupported foreign code and malformed
# constructs. Never invoke CPython/Go on these candidates.
PY_BAD=[
 ('unannotated','def f(x):\n    return x\n'),
 ('untyped_return','def f(x: bool):\n    return x\n'),
 ('int_helper','def f(x: int) -> int:\n    return x\n'),
 ('integer_truthiness','def f(x: bool) -> bool:\n    return x and 1\n'),
 ('int_equality','def f(x: bool) -> bool:\n    return 1 == 1\n'),
 ('mixed_equality','def f(x: bool) -> bool:\n    return x == 1\n'),
 ('ordered_comparison','def f(x: bool, y: bool) -> bool:\n    return x < y\n'),
 ('chained_equality','def f(x: bool, y: bool, z: bool) -> bool:\n    return x == y == z\n'),
 ('bitwise','def f(x: bool, y: bool) -> bool:\n    return x & y\n'),
 ('arithmetic','def f(x: bool) -> bool:\n    return x + True\n'),
 ('lazy_local','def f(x: bool, y: bool) -> bool:\n    a: bool = x and y\n    return a\n'),
 ('lazy_equality','def f(x: bool, y: bool) -> bool:\n    return (x or y) == True\n'),
 ('lazy_call_argument','def id(x: bool) -> bool:\n    return x\ndef f(x: bool, y: bool) -> bool:\n    return id(x and y)\n'),
 ('unknown_even_skipped','def f(x: bool) -> bool:\n    return False and missing(x)\n'),
 ('self_recursion','def f(x: bool) -> bool:\n    return False and f(x)\n'),
 ('forward_call','def f(x: bool) -> bool:\n    return g(x)\ndef g(x: bool) -> bool:\n    return x\n'),
 ('mutation','def f(x: bool) -> bool:\n    x = False\n    return x\n'),
 ('local_shadow','def f(x: bool) -> bool:\n    x: bool = True\n    return x\n'),
 ('self_init','def f(x: bool) -> bool:\n    y: bool = y\n    return y\n'),
 ('unannotated_local','def f(x: bool) -> bool:\n    y = x\n    return y\n'),
 ('conditional_expression','def f(x: bool) -> bool:\n    return True if x else False\n'),
 ('if_without_else','def f(x: bool) -> bool:\n    if x:\n        return True\n    return False\n'),
 ('bad_indent','def f(x: bool) -> bool:\n  return x\n'),
 ('tab','def f(x: bool) -> bool:\n\treturn x\n'),
 ('semicolons','def f(x: bool) -> bool:\n    return x;\n'),
 ('inline_suite','def f(x: bool) -> bool: return x\n'),
 ('comment','# comment\ndef f(x: bool) -> bool:\n    return x\n'),
 ('import','import os\ndef f(x: bool) -> bool:\n    return x\n'),
 ('decorator','@staticmethod\ndef f(x: bool) -> bool:\n    return x\n'),
 ('top_level_execution','print("not run")\ndef f(x: bool) -> bool:\n    return x\n'),
 ('keyword_call','def id(x: bool) -> bool:\n    return x\ndef f(x: bool) -> bool:\n    return id(x=x)\n'),
 ('default_param','def f(x: bool = True) -> bool:\n    return x\n'),
 ('attribute','def f(x: bool) -> bool:\n    return x.real\n'),
 ('lambda','def f(x: bool) -> bool:\n    return lambda: x\n'),
 ('async','async def f(x: bool) -> bool:\n    return x\n'),
 ('loop','def f(x: bool) -> bool:\n    while x:\n        return True\n    return False\n'),
]
PY_BAD_MAIN=[('bool_main','def main() -> bool:\n    return True\n'),
             ('main_parameter','def main(x: bool) -> int:\n    return 0\n'),
             ('bool_as_int','def main() -> int:\n    return True\n'),
             ('int_overflow','def main() -> int:\n    return 9223372036854775808\n'),
             ('int_underflow','def main() -> int:\n    return -9223372036854775809\n'),
             ('main_arithmetic','def main() -> int:\n    return 1 + 1\n'),
             ('main_float','def main() -> int:\n    return 1.0\n'),
             ('main_truthiness','def main() -> int:\n    if 1:\n        return 1\n    else:\n        return 0\n'),
             ('missing_main','def f(x: bool) -> bool:\n    return x\n')]
GO_BAD=[
 ('grouped_parameters','func f(a, b bool) bool { return a }'),
 ('int_helper','func f(a int64) int64 { return a }'),
 ('integer_truthiness','func f(a bool) bool { return a && 1 }'),
 ('int_equality','func f(a bool) bool { return 1 == 1 }'),
 ('mixed_equality','func f(a bool) bool { return a == 1 }'),
 ('ordered_comparison','func f(a bool, b bool) bool { return a < b }'),
 ('chained_equality','func f(a bool,b bool,c bool) bool { return a==b==c }'),
 ('arithmetic','func f(a bool) bool { return a+true }'),
 ('bitwise','func f(a bool,b bool) bool { return a&b }'),
 ('lazy_local','func f(a bool,b bool) bool { var x bool=a&&b; return x }'),
 ('lazy_equality','func f(a bool,b bool) bool { return (a||b)==true }'),
 ('lazy_arg','func id(a bool) bool { return a }; func f(a bool,b bool) bool { return id(a&&b) }'),
 ('unknown_skipped','func f(a bool) bool { return false&&missing(a) }'),
 ('recursive','func f(a bool) bool { return false&&f(a) }'),
 ('forward_call','func f(a bool) bool { return g(a) }; func g(a bool) bool { return a }'),
 ('mutation','func f(a bool) bool { a=false; return a }'),
 ('short_decl','func f(a bool) bool { x:=a; return x }'),
 ('inferred_var','func f(a bool) bool { var x=a; return x }'),
 ('shadow','func f(a bool) bool { var a bool=true; return a }'),
 ('self_init','func f(a bool) bool { var x bool=x; return x }'),
 ('uninitialized_var','func f(a bool) bool { var x bool; return x }'),
 ('pointer','func f(a *bool) bool { return *a }'),
 ('conversion','func f(a bool) bool { return bool(a) }'),
 ('comment','// comment\nfunc f(a bool) bool { return a }'),
 ('directive','//go:build linux\nfunc f(a bool) bool { return a }'),
 ('import','import "fmt"\nfunc f(a bool) bool { return a }'),
 ('global','var g bool\nfunc f(a bool) bool { return g }'),
 ('if_without_else','func f(a bool) bool { if a {return true}; return false }'),
 ('else_after_LF','func f(a bool) bool { if a {return true}\nelse{return false} }'),
 ('return_LF','func f(a bool) bool { return\na }'),
 ('missing_stmt_separator','func f(a bool) bool { var x bool=a return x }'),
 ('loop','func f(a bool) bool { for a {return true}; return false }'),
 ('named_return','func f(a bool) (x bool) { return a }'),
 ('generic','func f[T any](a T) T { return a }'),
 ('method','func (x bool) f(a bool) bool { return a }'),
]
GO_BAD_MAIN=[('bool_main','func main() bool { return true }'),
             ('main_parameter','func main(x bool) int64 { return 0 }'),
             ('bool_as_int','func main() int64 { return true }'),
             ('int_overflow','func main() int64 { return 9223372036854775808 }'),
             ('int_underflow','func main() int64 { return -9223372036854775809 }'),
             ('main_arithmetic','func main() int64 { return 1+1 }'),
             ('main_float','func main() int64 { return 1.0 }'),
             ('main_truthiness','func main() int64 { if 1 {return 1} else{return 0} }'),
             ('main_conversion','func main() int64 { return int64(1) }'),
             ('missing_main','func f(a bool) bool { return a }')]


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


def qualify(binary,reference,go,candidate_supports_js_import=False,candidate_supports_java_import=False,reference_supports_js_import=False,reference_supports_java_import=False,candidate_supports_ts_import=False,reference_supports_ts_import=False,candidate_supports_kotlin_import=False,reference_supports_kotlin_import=False,candidate_supports_csharp_import=False,reference_supports_csharp_import=False,candidate_supports_swift_import=False,reference_supports_swift_import=False,candidate_supports_zig_import=False,reference_supports_zig_import=False,candidate_supports_cpp_import=False,reference_supports_cpp_import=False,candidate_supports_wat_import=False,reference_supports_wat_import=False):
    binary=binary.resolve(strict=True);reference=reference.resolve(strict=True)
    counts=collections.Counter();observations={}
    def check(ok,category,detail):
        if not ok:raise AssertionError(f'{category}: {detail}')
        counts[category]+=1
    with tempfile.TemporaryDirectory(prefix='dur-ir8-typed-foreign-') as tmp:
        root=Path(tmp)
        def run(*args,exe=binary,reject=False):return invoke([exe,*args],root,reject=reject)
        def typed(*args,exe=binary,reject=False):return run('typed',*args,exe=exe,reject=reject)
        def vm(path,name,args):
            flags=['--function',name]
            for a in args:flags.extend(['--arg',str(a).lower()])
            return value(json.loads(typed('run',path,*flags)))
        caps=json.loads(typed('capabilities'));oldcaps=json.loads(typed('capabilities',exe=reference))
        check(caps.get('source_import') is True and exact_source_inventory(caps,candidate_supports_js_import,candidate_supports_java_import,candidate_supports_ts_import,candidate_supports_kotlin_import,candidate_supports_csharp_import,candidate_supports_swift_import,candidate_supports_zig_import,candidate_supports_cpp_import,candidate_supports_wat_import) and caps.get('machine_certification') is False,'boundary','new restricted language inventory')
        oldlangs=set(oldcaps.get('source_import_languages',[]))
        check(exact_source_inventory(oldcaps,reference_supports_js_import,reference_supports_java_import,reference_supports_ts_import,reference_supports_kotlin_import,reference_supports_csharp_import,reference_supports_swift_import,reference_supports_zig_import,reference_supports_cpp_import,reference_supports_wat_import,older_reference=True),'boundary','exact ordered reference source-only inventory')
        for lang,text in [('python',PYTHON),('go',GO)]:
            rows=cases(lang)
            for mutation in (False,True):
                wd=root/(lang+('-mutant' if mutation else '-positive'));wd.mkdir()
                foreign=wd/('original.py' if lang=='python' else 'original.go')
                source=mutated(text,lang) if mutation else text;foreign.write_text(source,encoding='ascii')
                old_emitted = typed('import-source',foreign,'--from',lang,exe=reference) if lang in oldlangs else None
                if old_emitted is None:
                    typed('import-source',foreign,'--from',lang,exe=reference,reject=True)
                    check(True,'baseline','prior typed importer refused new language')
                before=foreign.read_bytes();imported=wd/'imported.dur'
                emitted=typed('import-source',foreign,'--from',lang)
                if old_emitted is not None:
                    check(emitted==old_emitted,'baseline','prior typed import remains byte identical')
                typed('import-source',foreign,'--from',lang,'--out',imported)
                check(imported.read_bytes()==emitted and foreign.read_bytes()==before,'import','same source/output bytes')
                typed('import-source',foreign,'--from',lang,'--out',imported,reject=True)
                check(imported.read_bytes()==emitted,'import','no overwrite')
                ir=wd/'input.durir';ir.write_bytes(typed('ir',imported))
                check(ir.read_bytes().startswith(b'DURIR 8 i64-bool-checked\n') and typed('ir',ir)==ir.read_bytes(),'wire','canonical typed wire')
                restored=wd/'restored.dur';typed('recover',ir,'--out',restored)
                check(structural(typed('ir',restored))==structural(ir.read_bytes()),'recovery','exact IR8 structure ignoring source spans')
                native=native_observations(wd,source,lang,rows,go)
                actual={'native_original':native,'vm_source':[vm(imported,n,a) for n,a,_ in rows],
                        'vm_ir':[vm(ir,n,a) for n,a,_ in rows],'vm_recovered':[vm(restored,n,a) for n,a,_ in rows]}
                orig=[v for _,_,v in rows];expect=[oracle(n,a,lang,mutation) for n,a,_ in rows]
                desired={i for i,(a,b) in enumerate(zip(orig,expect)) if not same(a,b)}
                route={}
                for name,vals in actual.items():
                    diff={i for i,(a,b) in enumerate(zip(orig,vals)) if not same(a,b)}
                    wrong={i for i,(a,b) in enumerate(zip(expect,vals)) if not same(a,b)}
                    check(len(vals)==len(rows) and diff==desired and not wrong,'equivalence',(lang,mutation,name,sorted(wrong)[:10],sorted(diff^desired)[:10]))
                    route[name]={'tested':len(vals),'expected_mismatches':len(desired),'mismatches':len(diff),'unexpected':[]}
                observations[wd.name]=route
            # Boundary main literals on each native language, imported VM/IR/recovery;
            # a single trusted fixture per literal, same scratch compiler cache.
            wd=root/(lang+'-signed-boundaries');wd.mkdir();boundary_counts=collections.Counter()
            for n in EDGES:
                source=f'def main() -> int:\n    return {n}\n' if lang=='python' else f'package main\nfunc main() int64 {{ return {n} }}\n'
                foreign=wd/('literal.py' if lang=='python' else 'literal.go');foreign.write_text(source,encoding='ascii')
                imported=wd/'imported.dur';imported.write_bytes(typed('import-source',foreign,'--from',lang))
                ir=wd/'input.durir';ir.write_bytes(typed('ir',imported));restored=wd/'restored.dur'
                if restored.exists():restored.unlink()  # only our scratch artifact
                typed('recover',ir,'--out',restored)
                check(structural(typed('ir',restored))==structural(ir.read_bytes()),'signed-recovery',(lang,n))
                vals={'native_original':native_observations(wd,source,lang,[('main',(),n)],go)[0],
                      'vm_source':vm(imported,'main',()),'vm_ir':vm(ir,'main',()),'vm_recovered':vm(restored,'main',())}
                for name,v in vals.items():check(same(v,n),'signed-boundary',(lang,n,name,v));boundary_counts[name]+=1
            observations[wd.name]={name:{'tested':count,'expected_mismatches':0,'mismatches':0,'unexpected':[]} for name,count in boundary_counts.items()}
        # Fail closed for unadmitted/malformed source; no native execution.
        failures=[('python',n,s+'\ndef main() -> int:\n    return 0\n') for n,s in PY_BAD]
        failures.extend(('python',n,s) for n,s in PY_BAD_MAIN)
        failures.extend(('go',n,'package main\n'+s+'\nfunc main() int64 { return 0 }\n') for n,s in GO_BAD)
        failures.extend(('go',n,'package main\n'+s+'\n') for n,s in GO_BAD_MAIN)
        failures.append(('go','wrong_package','package other\nfunc main() int64 {return 0}\n'))
        failures.append(('go','missing_package','func main() int64 {return 0}\n'))
        admitted_python={'int_helper':('f',(42,),42),'int_equality':('f',(False,),True),'main_arithmetic':('main',(),2)}
        admitted_go=dict(admitted_python)
        for lang,name,body in failures:
            foreign=root/('bad.py' if lang=='python' else 'bad.go');foreign.write_text(body,encoding='ascii');dest=root/'bad.dur'
            if name in (admitted_python if lang=='python' else admitted_go):
                # Previously unsupported features now explicitly admitted.
                # Verify old refusal or byte compatibility, and new VM/native equality.
                fn,args,want=(admitted_python if lang=='python' else admitted_go)[name]
                new_bytes=typed('import-source',foreign,'--from',lang)
                prior_admitted=('Bool and/or i64' in oldcaps.get('generic_specialization','')) if lang=='python' else bool(oldcaps.get('source_import_go'))
                if prior_admitted:
                    check(new_bytes==typed('import-source',foreign,'--from',lang,exe=reference),'baseline','previous expanded typed foreign bytes')
                else:
                    typed('import-source',foreign,'--from',lang,exe=reference,reject=True)
                imported=root/'newly-supported.dur';imported.write_bytes(new_bytes)
                check(same(vm(imported,fn,args),want),'newly-admitted',(name,'vm'))
                check(same(native_observations(root,body,lang,[(fn,args,want)],go)[0],want),'newly-admitted',(name,'native'))
                continue
            typed('import-source',foreign,'--from',lang,'--out',dest,reject=True)
            check(not dest.exists() and foreign.read_text()==body,'refusal',(lang,name))
        for lang,minimal in [('python',b'def main() -> int:\n    return 0\n'),('go',b'package main\nfunc main() int64 { return 0 }\n')]:
            foreign=root/('bad.py' if lang=='python' else 'bad.go');dest=root/'bad.dur'
            for name,data in [('invalid_utf8',minimal+b'\xff'),('non_ascii',minimal+'é'.encode('utf-8')),
                              ('embedded_nul',minimal+b'\x00'),('oversize',minimal+b' '*65537)]:
                foreign.write_bytes(data);typed('import-source',foreign,'--from',lang,'--out',dest,reject=True)
                check(not dest.exists() and foreign.read_bytes()==data,'malformed-bytes',(lang,name))
        # Actual C and Rust source-only routes must not change ANY result bytes.
        for lang,snippet in [('c','#include <stdbool.h>\nbool both(bool a,bool b){return a&&b;}\nint main(void){if(both(true,false)){return 1;}else{return 42;}}\n'),
                             ('rust','fn both(a:bool,b:bool)->bool{a&&b}\nfn main()->i64{if both(true,false){1i64}else{42i64}}\n')]:
            old_src=root/('prior.c' if lang=='c' else 'prior.rs');old_src.write_text(snippet,encoding='ascii')
            old=typed('import-source',old_src,'--from',lang,exe=reference);new=typed('import-source',old_src,'--from',lang)
            check(old==new,'old-typed-import',lang);path=root/('prior-'+lang+'.dur');path.write_bytes(new)
            for args in [('ir',path),('run',path),*[('convert',path,'--to',x) for x in ('c','rust','python','go')]]:
                check(typed(*args)==typed(*args,exe=reference),'old-typed-bytes',(lang,args[0]))
        # Legacy source-only Python remains integer, and Go remains unsupported.
        legacy=root/'legacy.py';legacy.write_text('def main() -> int:\n    return 42\n',encoding='ascii')
        legacy_text=run('import-source',legacy,'--from','python')
        check(legacy_text==run('import-source',legacy,'--from','python',exe=reference),'legacy-import','Python IR1–7 unchanged')
        legacy_dur=root/'legacy.dur';legacy_dur.write_bytes(legacy_text)
        check(run('ir',legacy_dur)==run('ir',legacy_dur,exe=reference),'legacy-wire','byte-identical legacy')
        check(run('run',legacy_dur)==run('run',legacy_dur,exe=reference),'legacy-vm','byte-identical legacy')
        legacy_go=root/'legacy.go';legacy_go.write_text(GO,encoding='ascii')
        run('import-source',legacy_go,'--from','go',reject=True);run('import-source',legacy_go,'--from','go',exe=reference,reject=True)
        check(True,'boundary','legacy Go importer still unsupported')
    return {'binary_sha256':sha(binary.read_bytes()),'reference_sha256':sha(reference.read_bytes()),'counts':dict(counts),
            'observations':observations,'proof':False}


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--dur',type=Path,required=True);p.add_argument('--reference',type=Path,required=True)
    p.add_argument('--go',required=True);p.add_argument('--report',type=Path)
    for side in ('candidate','reference'):
        for lang in ('js','java','ts','kotlin','csharp','swift','zig','cpp','wat'):p.add_argument('--'+side+'-supports-'+lang+'-import',action='store_true')
    args=p.parse_args();result=qualify(args.dur,args.reference,args.go,args.candidate_supports_js_import,args.candidate_supports_java_import,args.reference_supports_js_import,args.reference_supports_java_import,args.candidate_supports_ts_import,args.reference_supports_ts_import,args.candidate_supports_kotlin_import,args.reference_supports_kotlin_import,args.candidate_supports_csharp_import,args.reference_supports_csharp_import,args.candidate_supports_swift_import,args.reference_supports_swift_import,args.candidate_supports_zig_import,args.reference_supports_zig_import,args.candidate_supports_cpp_import,args.reference_supports_cpp_import,args.candidate_supports_wat_import,args.reference_supports_wat_import);output=json.dumps(result,sort_keys=True,indent=2)+'\n'
    if args.report:
        with args.report.open('x') as file:file.write(output)
    print(output,end='')

if __name__=='__main__':main()
