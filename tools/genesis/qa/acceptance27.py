#!/usr/bin/env python3
"""Independent signed C/Rust importer + typed multi-source DPM qualification.
Only trusted fixtures execute natively. Finite tests, not a proof.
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

MIN=-(1<<63);MAX=(1<<63)-1
BOOL=(False,True)
EDGES=(MIN,MIN+1,-1,0,1,MAX-1,MAX)

C='''#include <stdint.h>
#include <stdbool.h>
int64_t invert(int64_t a){return ~a;}
int64_t mask(int64_t a,int64_t b){return a & b;}
int64_t clearbits(int64_t a,int64_t b){return a & ~b;}
int64_t bitmix(int64_t a,int64_t b,int64_t c){return a | b ^ ~c & b;}
bool eq(int64_t a,int64_t b){return a==b;}
bool neq(int64_t a,int64_t b){return a!=b;}
bool lt(int64_t a,int64_t b){return a<b;}
bool le(int64_t a,int64_t b){return a<=b;}
bool gt(int64_t a,int64_t b){return a>b;}
bool ge(int64_t a,int64_t b){return a>=b;}
int64_t selectmask(int64_t a,int64_t b,bool flag){const int64_t x=a^b;const bool y=lt(a,b);if(flag&&y){return x;}else{return invert(x);}}
bool gate(int64_t a,int64_t b,bool flag){return flag&&mask(a,b)!=INT64_C(0);}
bool alt(int64_t a,int64_t b,bool flag){return !(flag||a>=b);}
bool precedence(int64_t a,int64_t b,int64_t c){return (a | b ^ c & a)<b || a==c;}
int64_t constants(void){return (INT64_C(2)+INT64_C(3))*-INT64_C(7)-INT64_C(1);}
int64_t literalprec(void){return INT64_C(1)+INT64_C(2)*INT64_C(3)|INT64_C(4)^INT64_C(5);}
int64_t minlit(void){return INT64_MIN;}
int64_t maxlit(void){return INT64_MAX;}
int64_t negneg(void){return -(-INT64_C(42));}
int64_t edges(bool flag){if(flag){return INT64_MIN+INT64_C(1);}else{return INT64_MAX-INT64_C(1);}}
int64_t main(void){return selectmask(INT64_C(1),INT64_C(3),true);}
'''
RUST='''fn invert(a:i64)->i64{!a}
fn mask(a:i64,b:i64)->i64{a & b}
fn clearbits(a:i64,b:i64)->i64{a & !b}
fn bitmix(a:i64,b:i64,c:i64)->i64{a | b ^ !c & b}
fn eq(a:i64,b:i64)->bool{a==b}
fn neq(a:i64,b:i64)->bool{a!=b}
fn lt(a:i64,b:i64)->bool{a<b}
fn le(a:i64,b:i64)->bool{a<=b}
fn gt(a:i64,b:i64)->bool{a>b}
fn ge(a:i64,b:i64)->bool{a>=b}
fn selectmask(a:i64,b:i64,flag:bool)->i64{let x:i64=a^b;let y:bool=lt(a,b);if flag&&y {x}else{invert(x)}}
fn gate(a:i64,b:i64,flag:bool)->bool{flag&&mask(a,b)!=0i64}
fn alt(a:i64,b:i64,flag:bool)->bool{!(flag||a>=b)}
fn precedence(a:i64,b:i64,c:i64)->bool{a | b ^ c & a < b || a==c}
fn constants()->i64{(2i64+3i64)*-7i64-1i64}
fn literalprec()->i64{1i64+2i64*3i64|4i64^5i64}
fn minlit()->i64{-9223372036854775808i64}
fn maxlit()->i64{9223372036854775807i64}
fn negneg()->i64{-(-42i64)}
fn edges(flag:bool)->i64{if flag {-9223372036854775808i64+1i64}else{9223372036854775807i64-1i64}}
fn main()->i64{selectmask(1i64,3i64,true)}
'''

@dataclass(frozen=True)
class Case:
    name:str
    args:tuple
    result:int|bool|str


def same(a,b):return type(a) is type(b) and a==b

def sha(data):return hashlib.sha256(data).hexdigest()

def structural(raw):return [b' '.join(x.split()[:2]+x.split()[4:]) if x.startswith(b'fn ') else x for x in raw.splitlines()]


def oracle(name,args,mutant=False):
    if name=='invert':return -args[0]-1
    if name=='mask':return args[0]|args[1] if mutant else args[0]&args[1]
    if name=='clearbits':return args[0]&(-args[1]-1)
    if name=='bitmix':a,b,c=args;return a|(b^((-c-1)&b))
    if name=='eq':return args[0]==args[1]
    if name=='neq':return args[0]!=args[1]
    if name=='lt':return args[0]<args[1]
    if name=='le':return args[0]<=args[1]
    if name=='gt':return args[0]>args[1]
    if name=='ge':return args[0]>=args[1]
    if name=='selectmask':a,b,f=args;x=a^b;return x if f and a<b else -x-1
    if name=='gate':a,b,f=args;return f and oracle('mask',(a,b),mutant)!=0
    if name=='alt':a,b,f=args;return not(f or a>=b)
    if name=='precedence':a,b,c=args;return (a|(b^(c&a)))<b or a==c
    if name=='constants':return -36
    if name=='literalprec':return (1+2*3)|(4^5)
    if name=='minlit':return MIN
    if name=='maxlit':return MAX
    if name=='negneg':return 42
    if name=='edges':return MIN+1 if args[0] else MAX-1
    if name=='main':return 2
    raise ValueError(name)


def cases():
    sigs={'invert':(EDGES,), 'mask':(EDGES,EDGES),'clearbits':(EDGES,EDGES),'bitmix':(EDGES,)*3,
          'eq':(EDGES,EDGES),'neq':(EDGES,EDGES),'lt':(EDGES,EDGES),'le':(EDGES,EDGES),
          'gt':(EDGES,EDGES),'ge':(EDGES,EDGES),'selectmask':(EDGES,EDGES,BOOL),
          'gate':(EDGES,EDGES,BOOL),'alt':(EDGES,EDGES,BOOL),'precedence':(EDGES,)*3,
          'constants':(),'literalprec':(),'minlit':(),'maxlit':(),'negneg':(),'edges':(BOOL,),'main':()}
    return [Case(n,a,oracle(n,a)) for n,ds in sigs.items() for a in itertools.product(*ds)]


def mutated(source,language):
    marker='return a & b;' if language=='c' else '{a & b}'
    replacement='return a | b;' if language=='c' else '{a | b}'
    if source.count(marker)!=1:raise ValueError('mutation marker absent')
    return source.replace(marker,replacement,1)


def representative(rows):
    result=[]
    for name in dict.fromkeys(r.name for r in rows):
        group=[r for r in rows if r.name==name]
        indices={0,len(group)//2,len(group)-1}
        changed=[i for i,r in enumerate(group) if not same(r.result,oracle(r.name,r.args,True))]
        if changed:indices.update((changed[0],changed[-1]))
        result.extend(group[i] for i in sorted(indices))
    return result


def invoke(argv,cwd,*,reject=False,exit_code=None):
    p=subprocess.run([str(x) for x in argv],cwd=cwd,capture_output=True,timeout=180)
    if reject:
        if p.returncode==0 or p.stdout or not p.stderr:raise AssertionError(f'not clean refusal: {argv} {p.returncode} {p.stdout[:200]!r} {p.stderr[:500]!r}')
        return p.stderr
    if exit_code is not None:
        if p.returncode!=exit_code:raise AssertionError(f'{argv}: expected {exit_code}, got {p.returncode}: {p.stderr[:1000]!r}')
        return p.stdout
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


def c_arg(v):
    if type(v) is bool:return 'true' if v else 'false'
    if v==MIN:return 'INT64_MIN'
    if v<0:return f'(-INT64_C({-v}))'
    return f'INT64_C({v})'


def native_c(root,source,rows,cc):
    marker='int64_t main(void)'
    if source.count(marker)!=1:raise ValueError('unknown C fragment entry')
    # Only rename native hosted main, preserve all original function bodies.
    body=source.replace(marker,'int64_t foreign_entry(void)',1)
    body+='\n#include <stdio.h>\n#include <inttypes.h>\nint main(void){\n'
    for row in rows:
        name='foreign_entry' if row.name=='main' else row.name
        call=name+'('+','.join(c_arg(v) for v in row.args)+')'
        body+=f'puts({call}?"true":"false");\n' if type(row.result) is bool else f'printf("%" PRId64 "\\n",{call});\n'
    body+='return 0;}\n'
    p=root/'native.c';p.write_text(body,encoding='ascii');exe=root/'native-c-original'
    # Intentionally unparenthesized safe precedence fixtures; suppress only
    # stylistic parentheses warning. Undefined arithmetic remains fatal.
    invoke([cc,'-std=c11','-Wall','-Wextra','-Werror','-Wno-parentheses','-fsanitize=undefined','-fno-sanitize-recover=all',p,'-o',exe],root)
    lines=invoke([exe],root).decode('ascii').splitlines()
    if len(lines)!=len(rows):raise ValueError('native output count differs')
    vals=[]
    for line,row in zip(lines,rows):
        if type(row.result) is bool:
            if line not in ('true','false'):raise ValueError('native non-Bool output')
            vals.append(line=='true')
        else:
            n=int(line)
            if str(n)!=line or not MIN<=n<=MAX:raise ValueError('native non-i64 output')
            vals.append(n)
    return vals

C_BAD=[
 ('wrap_add','int64_t f(int64_t a){return a+INT64_C(1);}'),
 ('wrap_sub','int64_t f(int64_t a){return a-INT64_C(1);}'),
 ('wrap_mul','int64_t f(int64_t a){return a*INT64_C(2);}'),
 ('dynamic_neutral','int64_t f(int64_t a){return a+INT64_C(0);}'),
 ('dynamic_negate','int64_t f(int64_t a){return -a;}'),
 ('dynamic_unary_plus','int64_t f(int64_t a){return +a;}'),
 ('dynamic_div','int64_t f(int64_t a,int64_t b){return a/b;}'),
 ('dynamic_rem','int64_t f(int64_t a,int64_t b){return a%b;}'),
 ('literal_div','int64_t f(int64_t a){return INT64_C(2)/INT64_C(1);}'),
 ('literal_shift','int64_t f(int64_t a){return INT64_C(1)<<INT64_C(2);}'),
 ('dynamic_shl','int64_t f(int64_t a,int64_t b){return a<<b;}'),
 ('dynamic_shr','int64_t f(int64_t a,int64_t b){return a>>b;}'),
 ('literal_overflow','int64_t f(int64_t a){return INT64_MAX+INT64_C(1);}'),
 ('literal_underflow','int64_t f(int64_t a){return INT64_MIN-INT64_C(1);}'),
 ('intermediate_overflow','int64_t f(int64_t a){return INT64_C(0)*(INT64_MAX+INT64_C(1));}'),
 ('literal_mul_overflow','int64_t f(int64_t a){return INT64_MAX*INT64_C(2);}'),
 ('literal_negate_min','int64_t f(int64_t a){return -INT64_MIN;}'),
 ('oversize_macro','int64_t f(int64_t a){return INT64_C(9223372036854775808);}'),
 ('negative_macro','int64_t f(int64_t a){return INT64_C(-1);}'),
 ('bare_numeral','int64_t f(int64_t a){return 1;}'),
 ('literal_hex','int64_t f(int64_t a){return INT64_C(0xff);}'),
 ('unsigned_type','uint64_t f(uint64_t a){return a;}'),
 ('unsigned_macro','int64_t f(int64_t a){return UINT64_C(1);}'),
 ('other_int_width','long f(long a){return a;}'),
 ('cast','int64_t f(bool a){return (int64_t)a;}'),
 ('mixed_equality','bool f(int64_t a,bool b){return a==b;}'),
 ('bool_order','bool f(bool a,bool b){return a<b;}'),
 ('bool_bitwise','bool f(bool a,bool b){return a&b;}'),
 ('mixed_bitwise','int64_t f(int64_t a,bool b){return a|b;}'),
 ('int_not','bool f(int64_t a){return !a;}'),
 ('bool_complement','bool f(bool a){return ~a;}'),
 ('int_truthiness','bool f(int64_t a){if(a){return true;}else{return false;}}'),
 ('int_lazy','bool f(int64_t a,bool b){return a&&b;}'),
 ('lazy_local','bool f(int64_t a,int64_t b){const bool x=a<b&&b!=INT64_C(0);return x;}'),
 ('lazy_eq','bool f(int64_t a,int64_t b){return (a<b&&b!=INT64_C(0))==true;}'),
 ('lazy_arg','bool id(bool a){return a;} bool f(int64_t a,int64_t b){return id(a<b&&b!=INT64_C(0));}'),
 ('wrong_call_type','int64_t id(int64_t a){return a;} int64_t f(bool a){return id(a);}'),
 ('recursive','int64_t f(int64_t a){return f(a);}'),
 ('unknown_even_skipped','bool f(int64_t a){return false&&missing(a);}'),
 ('forward_call','int64_t f(int64_t a){return g(a);} int64_t g(int64_t a){return a;}'),
 ('mutable','int64_t f(int64_t a){a=INT64_C(1);return a;}'),
 ('nonconst_local','int64_t f(int64_t a){int64_t x=a;return x;}'),
 ('self_init','int64_t f(int64_t a){const int64_t x=x;return x;}'),
 ('pointer','int64_t f(int64_t *a){return *a;}'),
 ('comparison_chain','bool f(int64_t a,int64_t b,int64_t c){return a<b<c;}'),
 ('macro','\n#define X INT64_C(1)\nint64_t f(int64_t a){return X;}'),
]
RUST_BAD=[
 ('wrap_add','fn f(a:i64)->i64{a+1i64}'),
 ('wrap_sub','fn f(a:i64)->i64{a-1i64}'),
 ('wrap_mul','fn f(a:i64)->i64{a*2i64}'),
 ('dynamic_neutral','fn f(a:i64)->i64{a+0i64}'),
 ('dynamic_negate','fn f(a:i64)->i64{-a}'),
 ('dynamic_div','fn f(a:i64,b:i64)->i64{a/b}'),
 ('dynamic_rem','fn f(a:i64,b:i64)->i64{a%b}'),
 ('literal_div','fn f(a:i64)->i64{2i64/1i64}'),
 ('literal_shift','fn f(a:i64)->i64{1i64<<2i64}'),
 ('dynamic_shl','fn f(a:i64,b:i64)->i64{a<<b}'),
 ('dynamic_shr','fn f(a:i64,b:i64)->i64{a>>b}'),
 ('literal_overflow','fn f(a:i64)->i64{9223372036854775807i64+1i64}'),
 ('literal_underflow','fn f(a:i64)->i64{-9223372036854775808i64-1i64}'),
 ('intermediate_overflow','fn f(a:i64)->i64{0i64*(9223372036854775807i64+1i64)}'),
 ('literal_mul_overflow','fn f(a:i64)->i64{9223372036854775807i64*2i64}'),
 ('literal_negate_min','fn f(a:i64)->i64{-(-9223372036854775808i64)}'),
 ('literal_oob','fn f(a:i64)->i64{9223372036854775808i64}'),
 ('wrong_suffix','fn f(a:i64)->i64{1i32}'),
 ('suffixless','fn f(a:i64)->i64{1}'),
 ('unsigned_type','fn f(a:u64)->u64{a}'),
 ('cast','fn f(a:bool)->i64{a as i64}'),
 ('mixed_equality','fn f(a:i64,b:bool)->bool{a==b}'),
 ('bool_order','fn f(a:bool,b:bool)->bool{a<b}'),
 ('bool_bitwise','fn f(a:bool,b:bool)->bool{a&b}'),
 ('mixed_bitwise','fn f(a:i64,b:bool)->i64{a|b}'),
 ('int_truthiness','fn f(a:i64)->bool{if a {true}else{false}}'),
 ('int_lazy','fn f(a:i64,b:bool)->bool{a&&b}'),
 ('lazy_local','fn f(a:i64,b:i64)->bool{let x:bool=a<b&&b!=0i64;x}'),
 ('lazy_eq','fn f(a:i64,b:i64)->bool{(a<b&&b!=0i64)==true}'),
 ('lazy_arg','fn id(a:bool)->bool{a} fn f(a:i64,b:i64)->bool{id(a<b&&b!=0i64)}'),
 ('wrong_call_type','fn id(a:i64)->i64{a} fn f(a:bool)->i64{id(a)}'),
 ('recursive','fn f(a:i64)->i64{f(a)}'),
 ('unknown_even_skipped','fn f(a:i64)->bool{false&&missing(a)}'),
 ('mutable','fn f(a:i64)->i64{let mut x:i64=a;x=1i64;x}'),
 ('inferred_local','fn f(a:i64)->i64{let x=a;x}'),
 ('self_init','fn f(a:i64)->i64{let x:i64=x;x}'),
 ('pointer','fn f(a:&i64)->i64{*a}'),
 ('comparison_chain','fn f(a:i64,b:i64,c:i64)->bool{a<b<c}'),
 ('macro','fn f(a:i64)->i64{println!("x");a}'),
]


def project_manifest(name,entry='main.dur',modules=('lib.dur','util.dur')):
    return (f'DURPROJECT 3\nname {name}\nversion 0.1.0\nprofile typed\nentry {entry}\n'+''.join(f'module {x}\n' for x in modules)).encode('ascii')


def snapshot(folder):
    return {p.relative_to(folder):p.read_bytes() for p in folder.rglob('*') if p.is_file()}


def dpm_qualify(binary,reference,root,check,reference_supports_features=False):
    def run(*args,exe=binary,reject=False,exit_code=None):return invoke([exe,'typed',*args],root,reject=reject,exit_code=exit_code)
    def create(name,entry='main.dur',modules=('lib.dur','util.dur'),files=None):
        p=root/name;p.mkdir();(p/'dur.project').write_bytes(project_manifest(name,entry,modules))
        if files is None:files={'main.dur':'int main(){return combine(21,2);}\nint test_main(){if(combine(3,4)==12){return 0;}else{return 1;}}\n',
                               'lib.dur':'int combine(int a,int b){return a*b;}\nint test_lib(){return util(0);}\n',
                               'util.dur':'int util(int x){return x;}\nint test_aux(){if(combine(6,7)==42){return 0;}else{return 2;}}\n'}
        for path,text in files.items():(p/path).write_text(text,encoding='ascii')
        return p
    def refuse(p,verb):
        before=snapshot(p);run('project',verb,p,reject=True);check(snapshot(p)==before,'dpm-refusal',(p.name,verb))
    p=create('multi')
    if reference_supports_features:
        # Equal project name/content at unrelated scratch locations. The prior
        # supported DPM3 lock, build, run and test bytes must stay exact.
        previous_root=root/'reference-v3';previous_root.mkdir();previous=previous_root/'multi';previous.mkdir()
        for path,data in snapshot(p).items():(previous/path).write_bytes(data)
        run('project','lock',previous,exe=reference)
        check((previous/'dur.lock').is_file() and not(p/'dur.lock').exists(),'dpm-baseline','prior v3 accepted separate scratch project')
    else:
        run('project','lock',p,exe=reference,reject=True);check(not(p/'dur.lock').exists(),'dpm-baseline','old v3 refusal')
    for verb in ('check','build','run','test'):refuse(p,verb)
    # Independent canonical preimage: entry first, then sorted modules, with
    # one explicit LF between unchanged source bytes, exact old typed lower.
    source_names=('main.dur','lib.dur','util.dur')
    combined=root/'combined.dur';combined.write_bytes(b'\n'.join((p/n).read_bytes() for n in source_names))
    ir=run('ir',combined)
    run('project','lock',p)
    wanted=(f'DURLOCK 3\nprofile typed\nmanifest {sha((p/"dur.project").read_bytes())}\n'+''.join(f'source {n} {sha((p/n).read_bytes())}\n' for n in source_names)+f'ir {sha(ir)}\n').encode('ascii')
    check((p/'dur.lock').read_bytes()==wanted,'dpm-lock','exact canonical content hashes')
    refuse(p,'lock')
    before=snapshot(p);run('project','check',p);check(snapshot(p)==before,'dpm-readonly','check no writes')
    result=json.loads(run('project','run',p));check(value(result)==42,'dpm-cross-file','main calls aux function')
    suite=json.loads(run('project','test',p));check(suite['total']==3 and suite['passed']==3 and [x['name'] for x in suite['tests']]==['test_aux','test_lib','test_main'],'dpm-test','all source tests sorted')
    check(snapshot(p)==before,'dpm-readonly','run/test no writes')
    run('project','build',p);check((p/'project.durir').read_bytes()==ir,'dpm-build','same concatenated canonical IR')
    refuse(p,'build')
    if reference_supports_features:
        check((previous/'dur.lock').read_bytes()==(p/'dur.lock').read_bytes(),'dpm-baseline','prior v3 lock exact')
        for verb in ('check','run','test'):
            check(run('project',verb,previous,exe=reference)==run('project',verb,p),'dpm-baseline','prior v3 '+verb+' bytes')
        run('project','build',previous,exe=reference)
        check(snapshot(previous)==snapshot(p),'dpm-baseline','prior v3 build and entire inventory exact')
    # Stale auxiliary update must invalidate all required locked actions and
    # preserve the old artifact until explicit user re-lock (scratch only).
    (p/'util.dur').write_text('int util(int x){return x+1;}\nint test_aux(){return 0;}\n',encoding='ascii')
    for verb in ('check','build','run','test','lock'):refuse(p,verb)
    (p/'dur.lock').unlink();(p/'project.durir').unlink();run('project','lock',p)
    failing=json.loads(run('project','test',p,exit_code=1));check(failing['total']==3 and failing['passed']==2 and failing['failed']==1 and [x['name'] for x in failing['tests']]==['test_aux','test_lib','test_main'],'dpm-test','auxiliary change yields independent failure')
    # Existing v2 new/lock/build/run behavior remains byte-identical to reference.
    left=root/'v2-a';right=root/'v2-b';left.mkdir();right.mkdir();v2a=left/'same';v2b=right/'same'
    run('new',v2a,exe=reference);run('new',v2b);check(snapshot(v2a)==snapshot(v2b),'dpm-v2','starter exact')
    for x in (v2a,v2b):
        with (x/'main.dur').open('a') as f:f.write('int test_case(){return 0;}\n')
    for verb in ('lock','check','build','run','test'):
        a=run('project',verb,v2a,exe=reference);b=run('project',verb,v2b);check(a==b and snapshot(v2a)==snapshot(v2b),'dpm-v2',verb)
    # Invalid source/module inventory, ordering, aliases and independent parse.
    cases=[('duplicate',('lib.dur','lib.dur')),('unsorted',('util.dur','lib.dur')),('entryduplicate',('main.dur','util.dur')),
           ('traversal',('../lib.dur','util.dur')),('absolute',('/tmp/lib.dur','util.dur')),('badext',('lib.txt','util.dur')),
           ('casealias',('Lib.dur','lib.dur')),('reserved',('con.dur','util.dur')),('missing',('missing.dur','util.dur')),('empty',())]
    for name,mods in cases:
        bad=create('bad-'+name,modules=mods);refuse(bad,'lock');check(not(bad/'dur.lock').exists(),'dpm-no-lock',name)
    bad=create('bad-auxmain',files={'main.dur':'int entry(){return 0;}','lib.dur':'int main(){return 0;}','util.dur':'int util(){return 0;}'})
    refuse(bad,'lock')
    bad=create('bad-partial',files={'main.dur':'int main(){','lib.dur':'return 42;}','util.dur':'int util(){return 0;}'})
    refuse(bad,'lock')
    bad=create('bad-duplicate-fn',files={'main.dur':'int main(){return helper();}','lib.dur':'int helper(){return 1;}','util.dur':'int helper(){return 2;}'})
    refuse(bad,'lock')
    bad=create('bad-symlink');(bad/'lib.dur').unlink();(bad/'lib.dur').symlink_to('util.dur');refuse(bad,'lock')
    # Explicit module count boundaries; all authored files valid and standalone.
    for n in (7,8):
        modules=tuple(f'm{i}.dur' for i in range(n));files={x:f'int f{i}(){{return {i};}}\n' for i,x in enumerate(modules)};files['main.dur']='int main(){return f0();}\n'
        bound=create('bound'+str(n),modules=modules,files=files)
        if n==7:
            run('project','lock',bound);check(value(json.loads(run('project','run',bound)))==0,'dpm-bound','7 auxiliaries admitted')
        else:refuse(bound,'lock')


def qualify(binary,reference,cc='cc',rustc='rustc',go=None,skip_reexports=False,reference_supports_features=False,candidate_supports_static_rust=False,reference_supports_static_rust=False,candidate_supports_static_c=False,reference_supports_static_c=False,candidate_supports_mutable_rust=False,reference_supports_mutable_rust=False):
    binary=binary.resolve(strict=True);reference=reference.resolve(strict=True)
    if not go and not skip_reexports:raise ValueError('Go compiler required for native reexport')
    if reference_supports_static_rust and not candidate_supports_static_rust:raise ValueError('reference static Rust requires candidate static mode')
    if reference_supports_static_c and not candidate_supports_static_c:raise ValueError('reference static C requires candidate static mode')
    counts=collections.Counter();observations={};rows=cases();subset=representative(rows)
    def check(ok,category,detail):
        if not ok:raise AssertionError(f'{category}: {detail}')
        counts[category]+=1
    with tempfile.TemporaryDirectory(prefix='dur-ir8-c-rust-dpm3-') as tmp:
        root=Path(tmp)
        def run(*args,exe=binary,reject=False):return invoke([exe,*args],root,reject=reject)
        def typed(*args,exe=binary,reject=False):return run('typed',*args,exe=exe,reject=reject)
        # Prior full C/Rust source-only fixtures remain byte-identical.
        import acceptance22 as oldqa
        for lang,text in [('c-bool',oldqa.C_BOOL),('c-native',oldqa.C_NATIVE),('rust',oldqa.RUST)]:
            target='rust' if lang=='rust' else 'c';foreign=root/('previous.rs' if target=='rust' else 'previous.c');foreign.write_text(text,encoding='ascii')
            previous=typed('import-source',foreign,'--from',target,exe=reference);current=typed('import-source',foreign,'--from',target)
            check(previous==current,'old-import',lang);src=root/('previous-'+lang+'.dur');src.write_bytes(current)
            for args in [('ir',src),('run',src),*[('convert',src,'--to',x) for x in ('c','rust','python','go')]]:
                check(typed(*args)==typed(*args,exe=reference),'old-bytes',(lang,args[0]))
        def compare(route,name,vals,selected,mutation):
            orig=[r.result for r in selected];expect=[oracle(r.name,r.args,mutation) for r in selected]
            desired={i for i,(a,b) in enumerate(zip(orig,expect)) if not same(a,b)}
            diff={i for i,(a,b) in enumerate(zip(orig,vals)) if not same(a,b)}
            wrong={i for i,(a,b) in enumerate(zip(expect,vals)) if not same(a,b)}
            check(len(vals)==len(selected) and diff==desired and not wrong,'equivalence',(name,sorted(wrong)[:10],sorted(diff^desired)[:10]))
            route[name]={'tested':len(vals),'expected_mismatches':len(desired),'mismatches':len(diff),'unexpected':[]}
        for lang,original in [('c',C),('rust',RUST)]:
            for mutation in (False,True):
                wd=root/(lang+('-mutant' if mutation else '-positive'));wd.mkdir()
                source=mutated(original,lang) if mutation else original
                foreign=wd/('original.c' if lang=='c' else 'original.rs');foreign.write_text(source,encoding='ascii');before=foreign.read_bytes()
                if reference_supports_features:
                    previous=typed('import-source',foreign,'--from',lang,exe=reference)
                else:
                    typed('import-source',foreign,'--from',lang,exe=reference,reject=True);check(True,'baseline','prior mixed signed source rejected')
                imported=wd/'imported.dur';emitted=typed('import-source',foreign,'--from',lang);typed('import-source',foreign,'--from',lang,'--out',imported)
                if reference_supports_features:
                    check(previous==emitted,'baseline','previous signed '+lang+' source exact')
                    for args in [('ir',imported),('run',imported),*[('convert',imported,'--to',x) for x in ('c','rust','python','go')]]:
                        check(typed(*args)==typed(*args,exe=reference),'baseline','previous signed '+lang+' exact '+args[0])
                check(imported.read_bytes()==emitted and foreign.read_bytes()==before,'import','same source/output bytes')
                typed('import-source',foreign,'--from',lang,'--out',imported,reject=True);check(imported.read_bytes()==emitted,'import','no overwrite')
                ir=wd/'source.durir';ir.write_bytes(typed('ir',imported));check(ir.read_bytes().startswith(b'DURIR 8 i64-bool-checked\n') and typed('ir',ir)==ir.read_bytes(),'wire','canonical typed wire')
                restored=wd/'restored.dur';typed('recover',ir,'--out',restored)
                check(structural(typed('ir',restored))==structural(ir.read_bytes()),'recovery','exact IR8 structure ignoring source spans')
                route={}
                native=native_c(wd,source,rows,cc) if lang=='c' else oldqa.native_observations(wd,source,'rust',[(r.name,r.args,r.result) for r in rows],cc,rustc)
                compare(route,'native_original_'+lang,native,rows,mutation)
                for path,name in [(imported,'vm_source'),(ir,'vm_ir'),(restored,'vm_recovered')]:
                    compare(route,name,[vm(binary,path,row) for row in rows],rows,mutation)
                if not skip_reexports:
                    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
                    import trinity_ir8 as tr
                    original_fns=tr.BOOL_FNS;tr.BOOL_FNS={r.name for r in rows if type(r.result) is bool}
                    try:
                        for target in ('c','rust','python','go'):
                            compare(route,'native_reexport_'+target,tr.native_results(binary,ir,subset,target,cc,rustc,go),subset,mutation)
                    finally:tr.BOOL_FNS=original_fns
                observations[wd.name]=route
        badout=root/'bad.dur'
        for lang,fixtures in [('c',C_BAD),('rust',RUST_BAD)]:
            for name,body in fixtures:
                bad=root/('bad.c' if lang=='c' else 'bad.rs')
                source='#include <stdint.h>\n#include <stdbool.h>\n'+body+'\nint64_t main(void){return INT64_C(0);}\n' if lang=='c' else body+'\nfn main()->i64{0i64}\n'
                bad.write_text(source,encoding='ascii')
                newly_admitted={'literal_div':2,'literal_shift':4}
                if candidate_supports_mutable_rust and lang=='rust' and name=='mutable':
                    current=typed('import-source',bad,'--from','rust');wd=root/'new-mutable-rust';wd.mkdir();src=wd/'source.dur';src.write_bytes(current)
                    if reference_supports_mutable_rust:
                        check(current==typed('import-source',bad,'--from','rust',exe=reference) and typed('ir',src)==typed('ir',src,exe=reference),'mutable-baseline','exact previous source/IR')
                    else:typed('import-source',bad,'--from','rust',exe=reference,reject=True);check(True,'mutable-baseline','prior refusal')
                    ir=wd/'source.durir';ir.write_bytes(typed('ir',src));restored=wd/'restored.dur';typed('recover',ir,'--out',restored)
                    row=Case('f',(7,),1);native_source=wd/'native.rs'
                    native_source.write_text('#![allow(unused_assignments)]\n'+oldqa.native_source(source,'rust',[(row.name,row.args,row.result),('main',(),0)]),encoding='ascii')
                    native_exe=wd/'native-run';invoke([rustc,'-C','overflow-checks=yes',native_source,'-o',native_exe],wd)
                    check(invoke([native_exe],wd).decode('ascii').splitlines()==['1','0'] and all(same(vm(binary,p,row),1) for p in (src,ir,restored)),'mutable-admitted','Rust native and three VM routes')
                elif candidate_supports_static_c and lang=='c' and name in newly_admitted:
                    current=typed('import-source',bad,'--from','c');wd=root/('new-static-c-'+name);wd.mkdir();src=wd/'source.dur';src.write_bytes(current)
                    if reference_supports_static_c:
                        check(current==typed('import-source',bad,'--from','c',exe=reference),'static-baseline','previous static C source exact '+name)
                        for args in [('ir',src),('run',src),*[('convert',src,'--to',x) for x in ('c','rust','python','go')]]:
                            check(typed(*args)==typed(*args,exe=reference),'static-baseline','previous static C exact '+args[0])
                    else:
                        typed('import-source',bad,'--from','c',exe=reference,reject=True);check(True,'static-baseline','prior C refusal '+name)
                    ir=wd/'source.durir';ir.write_bytes(typed('ir',src));restored=wd/'restored.dur';typed('recover',ir,'--out',restored)
                    check(structural(typed('ir',restored))==structural(ir.read_bytes()),'static-admitted','canonical C recovery '+name)
                    row=Case('f',(7,),newly_admitted[name]);native_source=wd/'native.c'
                    # Keep source unchanged beyond hosted entry renaming. The
                    # historical fixture has an unused parameter; suppress
                    # only that warning, not UBSan.
                    body=source.replace('int64_t main(void)','int64_t foreign_entry(void)',1)
                    body+='\n#include <stdio.h>\n#include <inttypes.h>\nint main(void){printf("%" PRId64 "\\n",f(INT64_C(7)));printf("%" PRId64 "\\n",foreign_entry());return 0;}\n'
                    native_source.write_text(body,encoding='ascii')
                    native_exe=wd/'native-run';invoke([cc,'-std=c11','-Wall','-Wextra','-Werror','-Wno-unused-parameter','-fsanitize=undefined','-fno-sanitize-recover=all',native_source,'-o',native_exe],wd)
                    native_lines=invoke([native_exe],wd).decode('ascii').splitlines()
                    check(native_lines==[str(row.result),'0'] and all(same(vm(binary,p,row),row.result) for p in (src,ir,restored)),'static-admitted','C native and three VM routes '+name)
                elif candidate_supports_static_rust and lang=='rust' and name in newly_admitted:
                    current=typed('import-source',bad,'--from','rust');wd=root/('new-static-rust-'+name);wd.mkdir();src=wd/'source.dur';src.write_bytes(current)
                    if reference_supports_static_rust:
                        check(current==typed('import-source',bad,'--from','rust',exe=reference),'static-baseline','previous static source exact '+name)
                        for args in [('ir',src),('run',src),*[('convert',src,'--to',x) for x in ('c','rust','python','go')]]:
                            check(typed(*args)==typed(*args,exe=reference),'static-baseline','previous static exact '+args[0])
                    else:
                        typed('import-source',bad,'--from','rust',exe=reference,reject=True);check(True,'static-baseline','prior refusal '+name)
                    ir=wd/'source.durir';ir.write_bytes(typed('ir',src));restored=wd/'restored.dur';typed('recover',ir,'--out',restored)
                    check(structural(typed('ir',restored))==structural(ir.read_bytes()),'static-admitted','canonical recovery '+name)
                    row=Case('f',(7,),newly_admitted[name]);native_source=wd/'native.rs'
                    # Original historical refusal fixture intentionally has an
                    # unused parameter. Suppress only that lint in the trusted
                    # native driver, not the imported source or overflow checks.
                    native_source.write_text('#![allow(unused_variables)]\n'+oldqa.native_source(source,'rust',[(row.name,row.args,row.result),('main',(),0)]),encoding='ascii')
                    native_exe=wd/'native-run';invoke([rustc,'-C','overflow-checks=yes',native_source,'-o',native_exe],wd)
                    native_lines=invoke([native_exe],wd).decode('ascii').splitlines()
                    check(native_lines==[str(row.result),'0'] and all(same(vm(binary,p,row),row.result) for p in (src,ir,restored)),'static-admitted','native and three VM routes '+name)
                else:
                    typed('import-source',bad,'--from',lang,'--out',badout,reject=True)
                    check(not badout.exists() and bad.read_text()==source,'refusal',(lang,name))
        # Exact safe literal range: C's promoted/unsigned and Rust's signed
        # constant arithmetic cannot be silently reinterpreted as DUR.
        for lang in ('c','rust'):
            for name,expr in [('overflow_cancel','(MAX+1)-1'),('underflow_cancel','(MIN-1)+1'),('oversize_leaf','MAX+1')]:
                if lang=='c':
                    rendered=expr.replace('MAX','INT64_MAX').replace('MIN','INT64_MIN').replace('1','INT64_C(1)')
                    source='#include <stdint.h>\nint64_t main(void){return '+rendered+';}\n'
                else:
                    rendered=expr.replace('MAX','9223372036854775807i64').replace('MIN','-9223372036854775808i64')
                    # In this small fixed expression, suffix only standalone 1.
                    import re
                    rendered=re.sub(r'(?<![A-Za-z0-9])1(?![A-Za-z0-9])','1i64',rendered)
                    source='fn main()->i64{'+rendered+'}\n'
                bad=root/('bad.c' if lang=='c' else 'bad.rs');bad.write_text(source,encoding='ascii');typed('import-source',bad,'--from',lang,'--out',badout,reject=True)
                check(not badout.exists(),'intermediate-refusal',(lang,name))
        dpmroot=root/'dpm';dpmroot.mkdir();dpm_qualify(binary,reference,dpmroot,check,reference_supports_features)
    return {'binary_sha256':sha(binary.read_bytes()),'reference_sha256':sha(reference.read_bytes()),
            'counts':dict(counts),'vectors_per_language':len(rows),'reexport_vectors_per_language':len(subset),'observations':observations,'proof':False}


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--dur',type=Path,required=True);p.add_argument('--reference',type=Path,required=True)
    p.add_argument('--cc',default='cc');p.add_argument('--rustc',default='rustc');p.add_argument('--go');p.add_argument('--skip-reexports',action='store_true');p.add_argument('--reference-supports-signed-and-dpm3',action='store_true',help='reference admits signed C/Rust and DPM v3; compare exact bytes rather than refusal');p.add_argument('--candidate-supports-static-rust',action='store_true',help='positive-test newly admitted static Rust div/shift');p.add_argument('--reference-supports-static-rust',action='store_true',help='reference also admits static Rust; compare exact bytes instead of refusal');p.add_argument('--candidate-supports-static-c',action='store_true');p.add_argument('--reference-supports-static-c',action='store_true');p.add_argument('--candidate-supports-mutable-rust',action='store_true');p.add_argument('--reference-supports-mutable-rust',action='store_true');p.add_argument('--report',type=Path)
    args=p.parse_args();result=qualify(args.dur,args.reference,args.cc,args.rustc,args.go,args.skip_reexports,args.reference_supports_signed_and_dpm3,args.candidate_supports_static_rust,args.reference_supports_static_rust,args.candidate_supports_static_c,args.reference_supports_static_c,args.candidate_supports_mutable_rust,args.reference_supports_mutable_rust);text=json.dumps(result,sort_keys=True,indent=2)+'\n'
    if args.report:
        with args.report.open('x') as file:file.write(text)
    print(text,end='')

if __name__=='__main__':main()
