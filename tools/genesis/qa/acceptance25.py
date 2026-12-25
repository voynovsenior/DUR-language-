#!/usr/bin/env python3
"""Independent mixed typed Python import and multi-instantiation qualification.
Trusted hand-authored fixtures, finite differential observations; not proof.
"""
from __future__ import annotations

import argparse
import collections
from dataclasses import dataclass
import hashlib
import itertools
import json
from pathlib import Path
import subprocess
import sys
import tempfile

MIN = -(1 << 63)
MAX = (1 << 63) - 1
BOOL = (False, True)
EDGES = (MIN, MIN+1, -2, -1, 0, 1, 2, MAX-1, MAX)

GENERIC='''T keep<T>(T a){T x=a;return x;}
T pick<T>(bool flag,T a,T b){T x=a;if(flag){return x;}else{return b;}}
bool constant<T>(T unused){return true;}
bool keepb(bool a){return keep::<bool>(a);}
int keepi(int a){return keep::<int>(a);}
bool pickb(bool flag,bool a,bool b){return pick::<bool>(flag,a,b);}
int picki(bool flag,int a,int b){return pick::<int>(flag,a,b);}
bool constb(bool a){return constant::<bool>(a);}
bool consti(int a){return constant::<int>(a);}
bool wrapb(bool a,bool b){return pick::<bool>(constant::<bool>(a),keep::<bool>(a),b);}
int wrapi(int a,int b){return pick::<int>(constant::<int>(a),keep::<int>(a),b);}
int main(){if(pickb(false,false,true)){return picki(true,42,17);}else{return 0;}}
'''

# An independently handwritten nongeneric monomorph, used only structurally.
# Once the specialization names are agreed they are concrete scalar functions.
MONOMORPH='''bool keep__genesis_bool(bool a){bool x=a;return x;}
int keep__genesis_i64(int a){int x=a;return x;}
bool pick__genesis_bool(bool flag,bool a,bool b){bool x=a;if(flag){return x;}else{return b;}}
int pick__genesis_i64(bool flag,int a,int b){int x=a;if(flag){return x;}else{return b;}}
bool constant__genesis_bool(bool unused){return true;}
bool constant__genesis_i64(int unused){return true;}
bool keepb(bool a){return keep__genesis_bool(a);}
int keepi(int a){return keep__genesis_i64(a);}
bool pickb(bool flag,bool a,bool b){return pick__genesis_bool(flag,a,b);}
int picki(bool flag,int a,int b){return pick__genesis_i64(flag,a,b);}
bool constb(bool a){return constant__genesis_bool(a);}
bool consti(int a){return constant__genesis_i64(a);}
bool wrapb(bool a,bool b){return pick__genesis_bool(constant__genesis_bool(a),keep__genesis_bool(a),b);}
int wrapi(int a,int b){return pick__genesis_i64(constant__genesis_i64(a),keep__genesis_i64(a),b);}
int main(){if(pickb(false,false,true)){return picki(true,42,17);}else{return 0;}}
'''

PYTHON='''def invert(a: int) -> int:
    return ~a

def mask(a: int, b: int) -> int:
    return a & b

def bitmix(a: int, b: int, c: int) -> int:
    return a | b ^ ~c & b

def eq(a: int, b: int) -> bool:
    return a == b

def neq(a: int, b: int) -> bool:
    return a != b

def lt(a: int, b: int) -> bool:
    return a < b

def le(a: int, b: int) -> bool:
    return a <= b

def gt(a: int, b: int) -> bool:
    return a > b

def ge(a: int, b: int) -> bool:
    return a >= b

def select(a: int, b: int, flag: bool) -> int:
    x: int = a ^ b
    y: bool = lt(a, b)
    if flag and y:
        return x
    else:
        return invert(x)

def gate(a: int, b: int, flag: bool) -> bool:
    return flag and mask(a, b) != 0

def alt(a: int, b: int, flag: bool) -> bool:
    return not (flag or a >= b)

def precedence(a: int, b: int, c: int) -> bool:
    return a | b ^ c & a < b or a == c

def constants() -> int:
    return (2 + 3) * -7 - 1

def edges(flag: bool) -> int:
    if flag:
        return -9223372036854775808 + 1
    else:
        return 9223372036854775807 - 1

def main() -> int:
    return select(1, 3, True)
'''

@dataclass(frozen=True)
class Case:
    name:str
    args:tuple
    result:int|bool|str


def same(a,b):return type(a) is type(b) and a==b

def sha(data):return hashlib.sha256(data).hexdigest()

def structural(raw):return [b' '.join(x.split()[:2]+x.split()[4:]) if x.startswith(b'fn ') else x for x in raw.splitlines()]


def generic_oracle(name,args,mutant=False):
    if name in ('keepb','keepi'):return args[0]
    if name in ('pickb','picki'):
        flag,a,b=args
        return a if flag!=mutant else b
    if name in ('constb','consti'):return True
    if name in ('wrapb','wrapi'):return args[1] if mutant else args[0]
    if name=='main':return 0 if mutant else 42
    raise ValueError(name)


def py_oracle(name,args,mutant=False):
    if name=='invert':return -args[0]-1
    if name=='mask':return args[0] | args[1] if mutant else args[0]&args[1]
    if name=='bitmix':a,b,c=args;return a | (b ^ ((-c-1)&b))
    if name=='eq':return args[0]==args[1]
    if name=='neq':return args[0]!=args[1]
    if name=='lt':return args[0]<args[1]
    if name=='le':return args[0]<=args[1]
    if name=='gt':return args[0]>args[1]
    if name=='ge':return args[0]>=args[1]
    if name=='select':a,b,f=args;x=a^b;return x if f and a<b else -x-1
    if name=='gate':a,b,f=args;return f and py_oracle('mask',(a,b),mutant)!=0
    if name=='alt':a,b,f=args;return not(f or a>=b)
    if name=='precedence':a,b,c=args;return (a | (b ^ (c&a)))<b or a==c
    if name=='constants':return -36
    if name=='edges':return MIN+1 if args[0] else MAX-1
    if name=='main':return 2
    raise ValueError(name)


def generic_cases():
    sigs={'keepb':(BOOL,), 'keepi':(EDGES,), 'pickb':(BOOL,BOOL,BOOL), 'picki':(BOOL,EDGES,EDGES),
          'constb':(BOOL,), 'consti':(EDGES,), 'wrapb':(BOOL,BOOL), 'wrapi':(EDGES,EDGES), 'main':()}
    return [Case(n,a,generic_oracle(n,a)) for n,ds in sigs.items() for a in itertools.product(*ds)]


def py_cases():
    sigs={'invert':(EDGES,), 'mask':(EDGES,EDGES), 'bitmix':(EDGES,)*3,
          'eq':(EDGES,EDGES),'neq':(EDGES,EDGES),'lt':(EDGES,EDGES),'le':(EDGES,EDGES),
          'gt':(EDGES,EDGES),'ge':(EDGES,EDGES),'select':(EDGES,EDGES,BOOL),
          'gate':(EDGES,EDGES,BOOL),'alt':(EDGES,EDGES,BOOL),'precedence':(EDGES,)*3,
          'constants':(),'edges':(BOOL,),'main':()}
    return [Case(n,a,py_oracle(n,a)) for n,ds in sigs.items() for a in itertools.product(*ds)]


def generic_mutant(source):
    old='if(flag){return x;}else{return b;}'
    # Both instantiated bodies are affected by one template mutation.
    if old not in source:raise ValueError('mutation marker absent')
    return source.replace(old,'if(flag){return b;}else{return x;}',1)


def python_mutant(source):
    old='return a & b'
    if old not in source:raise ValueError('mutation marker absent')
    return source.replace(old,'return a | b',1)


def invoke(argv,cwd,*,reject=False):
    p=subprocess.run([str(x) for x in argv],cwd=cwd,capture_output=True,timeout=180)
    if reject:
        if p.returncode==0 or p.stdout or not p.stderr:raise AssertionError(f'not clean refusal: {argv} {p.returncode} {p.stdout[:200]!r} {p.stderr[:500]!r}')
        return p.stderr
    if p.returncode or p.stderr:raise AssertionError(f'{argv}: {p.returncode} {p.stdout[:200]!r} {p.stderr[:1000]!r}')
    return p.stdout


def value(report):
    if report.get('profile')!='genesis-typed-vm-v1' or report.get('outcome')!='returned':raise ValueError(f'not returned VM {report}')
    cell=report['value']
    if set(cell)=={'bool'} and type(cell['bool']) is bool:return cell['bool']
    if set(cell)=={'int'} and type(cell['int']) is str:
        n=int(cell['int'])
        if MIN<=n<=MAX and str(n)==cell['int']:return n
    raise ValueError(f'invalid typed cell {cell!r}')


def vm(binary,path,row,trace=0):
    flags=['--function',row.name,'--trace',str(trace)]
    for a in row.args:flags.extend(['--arg',str(a).lower()])
    return value(json.loads(invoke([binary,'typed','run',path,*flags],path.parent)))


def native_python(root,source,rows):
    # Original function bodies are byte-identical; add only trusted driver.
    body=source+'\nif __name__ == "__main__":\n'
    for row in rows:
        call=row.name+'('+','.join(repr(x) for x in row.args)+')'
        body+=f'    v = {call}\n    assert type(v) is {"bool" if type(row.result) is bool else "int"}\n    print(v)\n'
    p=root/'native.py';p.write_text(body,encoding='ascii')
    lines=invoke([sys.executable,'-I',p],root).decode('ascii').splitlines()
    if len(lines)!=len(rows):raise ValueError('native output count differs')
    vals=[]
    for line,row in zip(lines,rows):
        if type(row.result) is bool:
            if line not in ('True','False'):raise ValueError('native non-Bool output')
            vals.append(line=='True')
        else:
            n=int(line)
            if str(n)!=line or not MIN<=n<=MAX:raise ValueError('native non-i64 output')
            vals.append(n)
    return vals

GENERIC_BAD=[
 'T id<T>(T a){return a;} int main(){return id(42);}',
 'T id<T>(T a){return a;} int main(){return id::<int>(true);}',
 'T id<T>(T a){return a;} int main(){return 0;}',
 'T id<T>(T a){return 1;} int main(){return id::<int>(42);}',
 'T id<T>(T a){return a+1;} int main(){return id::<int>(42);}',
 'T id<T>(T a){return a;} T wrap<T>(T a){return id(a);} int main(){return wrap::<int>(42);}',
 'T id<T>(T a){return a;} T wrap<T>(T a){int x=id::<int>(1);return a;} int main(){return wrap::<int>(42);}',
 'T rec<T>(T a){return rec(a);} int main(){return rec::<int>(42);}',
 'T id<T>(T a){mut T x=a;return x;} int main(){return id::<int>(42);}',
 'T id<T>(T a){if(true){T x=a;return x;}else{return a;}} int main(){return id::<int>(42);}',
 'T foo<T,U>(T a,U b){return a;} int main(){return foo::<int,bool>(42,true);}',
 'T foo<T,U,V>(T a,U b,V c){return a;} int main(){return foo::<int,bool,int>(42,true,0);}',
 'int f<T>(int a){return a;} int main(){return f::<int>(42);}',
 'T unused<T>(T a){return a;} T id<T>(T a){return a;} int main(){return id::<int>(42);}',
 'T id<T>(T a){return a;} int main(){return id::<int>(42)+id(1);}',
 'T id<T>(T a){return a;} int id__genesis_i64(int a){return a;} int main(){if(id::<bool>(true)){return id::<int>(42);}else{return 0;}}',
 'T id<T>(T a){return a;} int main(){int id__genesis_i64=42;if(id::<bool>(true)){return id::<int>(id__genesis_i64);}else{return 0;}}',
]
PY_BAD=[
 ('dynamic_add','def f(a: int) -> int:\n    return a + 0\n'),
 ('dynamic_sub','def f(a: int) -> int:\n    return a - 1\n'),
 ('dynamic_mul','def f(a: int) -> int:\n    return a * 1\n'),
 ('floor_div','def f(a: int) -> int:\n    return a // 2\n'),
 ('remainder','def f(a: int) -> int:\n    return a % 2\n'),
 ('true_div','def f(a: int) -> int:\n    return a / 2\n'),
 ('left_shift','def f(a: int) -> int:\n    return a << 1\n'),
 ('right_shift','def f(a: int) -> int:\n    return a >> 1\n'),
 ('dynamic_negate','def f(a: int) -> int:\n    return -a\n'),
 ('power','def f(a: int) -> int:\n    return a ** 2\n'),
 ('typed_local_overflow','def f(a: int) -> int:\n    x: int = 9223372036854775807 + 1\n    return x\n'),
 ('intermediate_overflow','def f(a: int) -> int:\n    return 0 * (9223372036854775807 + 1)\n'),
 ('literal_underflow','def f(a: int) -> int:\n    return -9223372036854775808 - 1\n'),
 ('literal_mul_overflow','def f(a: int) -> int:\n    return 9223372036854775807 * 2\n'),
 ('literal_mul_minneg','def f(a: int) -> int:\n    return -9223372036854775808 * -1\n'),
 ('mixed_equality','def f(a: int,b: bool) -> bool:\n    return a == b\n'),
 ('bool_order','def f(a: bool,b: bool) -> bool:\n    return a < b\n'),
 ('bool_bitwise','def f(a: bool,b: bool) -> bool:\n    return a & b\n'),
 ('mixed_bitwise','def f(a: int,b: bool) -> int:\n    return a | b\n'),
 ('int_not','def f(a: int) -> bool:\n    return not a\n'),
 ('int_truthiness','def f(a: int) -> bool:\n    if a:\n        return True\n    else:\n        return False\n'),
 ('int_lazy_operand','def f(a: int,b: bool) -> bool:\n    return a and b\n'),
 ('int_lazy_return','def f(a: int,b: int) -> int:\n    return a or b\n'),
 ('lazy_local','def f(a: int,b: int) -> bool:\n    x: bool = a < b and b != 0\n    return x\n'),
 ('lazy_equality','def f(a: int,b: int) -> bool:\n    return (a < b and b != 0) == True\n'),
 ('lazy_call_arg','def id(a: bool) -> bool:\n    return a\ndef f(a: int,b: int) -> bool:\n    return id(a < b and b != 0)\n'),
 ('int_conversion','def f(a: bool) -> int:\n    return int(a)\n'),
 ('bool_conversion','def f(a: int) -> bool:\n    return bool(a)\n'),
 ('int_literal_oob','def f(a: int) -> int:\n    return 9223372036854775808\n'),
 ('wrong_call_type','def f(a: int) -> int:\n    return a\ndef g(a: bool) -> int:\n    return f(a)\n'),
 ('unknown_even_skipped','def f(a: int) -> bool:\n    return False and missing(a)\n'),
 ('self_recursion','def f(a: int) -> int:\n    return f(a)\n'),
 ('forward_call','def f(a: int) -> int:\n    return g(a)\ndef g(a: int) -> int:\n    return a\n'),
 ('annotation_mismatch','def f(a: int) -> int:\n    x: bool = a\n    return a\n'),
 ('bool_return_int','def f(a: bool) -> int:\n    return a\n'),
 ('chain','def f(a: int,b: int,c: int) -> bool:\n    return a < b < c\n'),
 ('cast_float','def f(a: int) -> int:\n    return float(a)\n'),
]


def bound_program(n):
    templates='\n'.join(f'T f{i}<T>(T a){{return a;}}' for i in range(n))
    bs=' '.join(f'bool v{i}=f{i}::<bool>(true);' for i in range(n))
    ints=' '.join(f'int v{i}=f{i}::<int>(42);' for i in range(n))
    return templates+f'\nbool b(){{{bs} return v0;}}\nint i(){{{ints} return v0;}}\nint main(){{if(b()){{return i();}}else{{return 0;}}}}\n'


def qualify(binary,reference,cc='cc',rustc='rustc',go=None,skip_native=False,reference_supports_features=False):
    binary=binary.resolve(strict=True);reference=reference.resolve(strict=True)
    counts=collections.Counter();observations={}
    def check(ok,category,detail):
        if not ok:raise AssertionError(f'{category}: {detail}')
        counts[category]+=1
    with tempfile.TemporaryDirectory(prefix='dur-ir8-multi-python-') as tmp:
        root=Path(tmp)
        def run(*args,exe=binary,reject=False):return invoke([exe,*args],root,reject=reject)
        def typed(*args,exe=binary,reject=False):return run('typed',*args,exe=exe,reject=reject)
        # Explicit baseline capability selection prevents a regression from
        # silently becoming a "feature absent" pass. Phase28 used a predecessor
        # without either feature; Phase29 and later use an admitted predecessor.
        baseline=root/'baseline.dur';baseline.write_text(GENERIC,encoding='ascii')
        oldpy=root/'baseline.py';oldpy.write_text(PYTHON,encoding='ascii')
        if reference_supports_features:
            for args in [('ir',baseline),('run',baseline),*[('convert',baseline,'--to',x) for x in ('c','rust','python','go')]]:
                check(typed(*args)==typed(*args,exe=reference),'baseline','previous dual specialization exact '+args[0])
            previous=typed('import-source',oldpy,'--from','python',exe=reference)
            current=typed('import-source',oldpy,'--from','python')
            check(previous==current,'baseline','previous mixed Python import exact')
            previous_dur=root/'previous-mixed.dur';previous_dur.write_bytes(current)
            for args in [('ir',previous_dur),('run',previous_dur),*[('convert',previous_dur,'--to',x) for x in ('c','rust','python','go')]]:
                check(typed(*args)==typed(*args,exe=reference),'baseline','previous mixed Python exact '+args[0])
        else:
            typed('ir',baseline,exe=reference,reject=True);check(True,'baseline','dual specialization refused previously')
            typed('import-source',oldpy,'--from','python',exe=reference,reject=True);check(True,'baseline','mixed Python refused previously')
        single='T keep<T>(T a){T x=a;return x;} int main(){return keep::<int>(42);}'
        baseline.write_text(single)
        for args in [('ir',baseline),('run',baseline),*[('convert',baseline,'--to',x) for x in ('c','rust','python','go')]]:
            check(typed(*args)==typed(*args,exe=reference),'old-single-specialization',args[0])
        # Prior pure Bool Python rendering and wire must be byte-identical.
        import acceptance24 as oldqa
        oldpy.write_text(oldqa.PYTHON,encoding='ascii');before=typed('import-source',oldpy,'--from','python',exe=reference);after=typed('import-source',oldpy,'--from','python')
        check(before==after,'old-python-import','exact prior Bool source')
        olddur=root/'old-python.dur';olddur.write_bytes(after)
        for args in [('ir',olddur),('run',olddur),*[('convert',olddur,'--to',x) for x in ('c','rust','python','go')]]:
            check(typed(*args)==typed(*args,exe=reference),'old-python-bytes',args[0])
        def compare(route,name,vals,rows,expected):
            orig=[r.result for r in rows];desired={i for i,(a,b) in enumerate(zip(orig,expected)) if not same(a,b)}
            diff={i for i,(a,b) in enumerate(zip(orig,vals)) if not same(a,b)}
            wrong={i for i,(a,b) in enumerate(zip(expected,vals)) if not same(a,b)}
            check(len(vals)==len(rows) and diff==desired and not wrong,'equivalence',(name,sorted(wrong)[:10],sorted(diff^desired)[:10]))
            route[name]={'tested':len(vals),'expected_mismatches':len(desired),'mismatches':len(diff),'unexpected':[]}
        # Multi-instantiation lane: independently handwritten concrete monomorph
        # must have exact canonical function inventory and op structure.
        rows=generic_cases()
        for mutant in (False,True):
            wd=root/('generic-mutant' if mutant else 'generic-positive');wd.mkdir()
            source=generic_mutant(GENERIC) if mutant else GENERIC
            src=wd/'source.dur';src.write_text(source,encoding='ascii')
            ir=wd/'source.durir';ir.write_bytes(typed('ir',src))
            check(ir.read_bytes().startswith(b'DURIR 8 i64-bool-checked\n') and typed('ir',ir)==ir.read_bytes(),'generic-wire','canonical IR8')
            mono=wd/'mono.dur';mono.write_text(MONOMORPH.replace('if(flag){return x;}else{return b;}','if(flag){return b;}else{return x;}') if mutant else MONOMORPH,encoding='ascii')
            check(structural(typed('ir',mono))==structural(ir.read_bytes()),'generic-monomorph','independent exact operation and function structure')
            restored=wd/'restored.dur';typed('recover',ir,'--out',restored)
            check(structural(typed('ir',restored))==structural(ir.read_bytes()),'generic-recovery','exact IR8 structure')
            expect=[generic_oracle(r.name,r.args,mutant) for r in rows];route={}
            for path,name in [(src,'vm_source'),(ir,'vm_ir'),(mono,'vm_monomorph'),(restored,'vm_recovered')]:
                compare(route,name,[vm(binary,path,row) for row in rows],rows,expect)
            # Direct concrete generated names must behave exactly like their wrappers.
            mapping={'keepb':'keep__genesis_bool','keepi':'keep__genesis_i64','pickb':'pick__genesis_bool','picki':'pick__genesis_i64',
                     'constb':'constant__genesis_bool','consti':'constant__genesis_i64'}
            for row in rows:
                if row.name in mapping:
                    direct=Case(mapping[row.name],row.args,row.result)
                    check(same(vm(binary,ir,direct),generic_oracle(row.name,row.args,mutant)),'direct-specialization',direct)
            if not skip_native:
                # Reuse prior qualified transport adapters only; data, monomorph
                # and expected values above are independently authored here.
                sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
                import trinity_ir8 as tr
                original_fns=tr.BOOL_FNS;tr.BOOL_FNS={r.name for r in rows if type(r.result) is bool}
                try:
                    for target in ['c','rust','python']+(['go'] if go else []):
                        compare(route,'native_'+target,tr.native_results(binary,ir,rows,target,cc,rustc,go),rows,expect)
                finally:tr.BOOL_FNS=original_fns
            observations[wd.name]=route
        # Mixed Python source-only lane: original CPython code (not emitted code)
        # vs imported source, canonical IR and recovered typed source.
        rows=py_cases()
        for mutant in (False,True):
            wd=root/('python-mutant' if mutant else 'python-positive');wd.mkdir()
            source=python_mutant(PYTHON) if mutant else PYTHON
            foreign=wd/'source.py';foreign.write_text(source,encoding='ascii');before=foreign.read_bytes()
            imported=wd/'imported.dur';emitted=typed('import-source',foreign,'--from','python');typed('import-source',foreign,'--from','python','--out',imported)
            check(imported.read_bytes()==emitted and foreign.read_bytes()==before,'python-import','stdout and file agree, source unchanged')
            typed('import-source',foreign,'--from','python','--out',imported,reject=True)
            check(imported.read_bytes()==emitted,'python-import','no overwrite')
            ir=wd/'source.durir';ir.write_bytes(typed('ir',imported));check(ir.read_bytes().startswith(b'DURIR 8 i64-bool-checked\n') and typed('ir',ir)==ir.read_bytes(),'python-wire','canonical IR8')
            restored=wd/'restored.dur';typed('recover',ir,'--out',restored);check(structural(typed('ir',restored))==structural(ir.read_bytes()),'python-recovery','exact IR8 structure')
            expect=[py_oracle(r.name,r.args,mutant) for r in rows];route={}
            compare(route,'native_original_python',native_python(wd,source,rows),rows,expect)
            for path,name in [(imported,'vm_source'),(ir,'vm_ir'),(restored,'vm_recovered')]:
                compare(route,name,[vm(binary,path,row) for row in rows],rows,expect)
            observations[wd.name]=route
        # Refuse illegal generic and unsupported Python source; no native execution.
        bad=root/'bad.dur';dest=root/'bad.out'
        admitted_nested="T id<T>(T a){return a;} T wrap<T>(T a){int x=id::<int>(1);return a;} int main(){return wrap::<int>(42);}"
        admitted_two="T foo<T,U>(T a,U b){return a;} int main(){return foo::<int,bool>(42,true);}"
        candidate_caps=json.loads(typed('capabilities'))
        supports_two='one or two independent scalar parameters' in candidate_caps.get('generic_specialization','')
        for source in GENERIC_BAD:
            bad.write_text(source,encoding='ascii')
            if reference_supports_features and source==admitted_nested:
                # Phase29's explicit concrete template-to-template call is a
                # deliberately widened rule; do not silently delete refusal.
                new_wire=typed('ir',bad)
                prior_caps=json.loads(typed('capabilities',exe=reference))
                if 'nested concrete calls' in prior_caps.get('generic_specialization',''):
                    check(new_wire==typed('ir',bad,exe=reference),'nested-concrete-baseline','previous nested concrete wire exact')
                    check(typed('run',bad)==typed('run',bad,exe=reference),'nested-concrete-baseline','previous nested concrete VM exact')
                else:
                    typed('ir',bad,exe=reference,reject=True);check(True,'nested-concrete-baseline','previous refusal')
                nested_wire=root/'nested-concrete.durir';nested_wire.write_bytes(new_wire)
                check(vm(binary,bad,Case('main',(),42))==42 and vm(binary,nested_wire,Case('main',(),42))==42,'nested-concrete','new explicit concrete result')
                nested_restored=root/'nested-concrete-restored.dur';typed('recover',nested_wire,'--out',nested_restored)
                check(structural(typed('ir',nested_restored))==structural(nested_wire.read_bytes()) and vm(binary,nested_restored,Case('main',(),42))==42,'nested-concrete','new canonical recovery')
            elif source==admitted_two and supports_two:
                new_wire=typed('ir',bad)
                prior_caps=json.loads(typed('capabilities',exe=reference))
                if 'one or two independent scalar parameters' in prior_caps.get('generic_specialization',''):
                    check(new_wire==typed('ir',bad,exe=reference),'two-param-baseline','previous two-param wire exact')
                    check(typed('run',bad)==typed('run',bad,exe=reference),'two-param-baseline','previous two-param VM exact')
                else:
                    typed('ir',bad,exe=reference,reject=True);check(True,'two-param-baseline','previous two-param refusal')
                two_wire=root/'two-param.durir';two_wire.write_bytes(new_wire)
                check(vm(binary,bad,Case('main',(),42))==42 and vm(binary,two_wire,Case('main',(),42))==42,'two-param','new explicit two-param result')
                restored=root/'two-param-restored.dur';typed('recover',two_wire,'--out',restored)
                check(structural(typed('ir',restored))==structural(two_wire.read_bytes()) and vm(binary,restored,Case('main',(),42))==42,'two-param','new canonical recovery')
            else:
                typed('ir',bad,'--out',dest,reject=True);check(not dest.exists(),'generic-refusal',source)
        name='a'*120;bad.write_text(f'T {name}<T>(T a){{return a;}} int main(){{if({name}::<bool>(true)){{return {name}::<int>(42);}}else{{return 0;}}}}')
        typed('ir',bad,'--out',dest,reject=True);check(not dest.exists(),'generic-refusal','generated symbol name over 128')
        for n in (62,63):
            bad.write_text(bound_program(n),encoding='ascii')
            if n==62:
                wire=typed('ir',bad);check(wire.count(b'\nfn ')==127,'generic-bound','127 concrete funcs admitted')
                check(vm(binary,bad,Case('main',(),42))==42,'generic-bound','large allowed case')
            else:
                typed('ir',bad,'--out',dest,reject=True);check(not dest.exists(),'generic-bound','129 concrete funcs refused')
        for name,s in PY_BAD:
            badpy=root/'bad.py';full=s+'\ndef main() -> int:\n    return 0\n';badpy.write_text(full,encoding='ascii')
            typed('import-source',badpy,'--from','python','--out',dest,reject=True)
            check(not dest.exists() and badpy.read_text()==full,'python-refusal',name)
    return {'binary_sha256':sha(binary.read_bytes()),'reference_sha256':sha(reference.read_bytes()),
            'counts':dict(counts),'observations':observations,'proof':False}


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--dur',type=Path,required=True);p.add_argument('--reference',type=Path,required=True)
    p.add_argument('--cc',default='cc');p.add_argument('--rustc',default='rustc');p.add_argument('--go');p.add_argument('--skip-native',action='store_true');p.add_argument('--reference-supports-features',action='store_true',help='reference admits dual instantiation and mixed Python; compare exact bytes instead of refusal');p.add_argument('--report',type=Path)
    args=p.parse_args();result=qualify(args.dur,args.reference,args.cc,args.rustc,args.go,args.skip_native,args.reference_supports_features);output=json.dumps(result,sort_keys=True,indent=2)+'\n'
    if args.report:
        with args.report.open('x') as file:file.write(output)
    print(output,end='')

if __name__=='__main__':main()
