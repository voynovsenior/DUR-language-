#!/usr/bin/env python3
"""Independent static checked Go / % << >> and typed memory-feature QA.
Trusted finite native fixtures only; not a formal proof.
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
EDGES=(MIN,MIN+1,-65,-2,-1,0,1,2,63,64,MAX-1,MAX)
COUNTS=(0,1,2,7,31,32,62,63)


class ArithmeticTrap(Exception):pass


def checked(n):
    if n<MIN or n>MAX:raise ArithmeticTrap('overflow')
    return n


def quotient(a,b):
    if b==0:raise ArithmeticTrap('division_by_zero')
    if a==MIN and b==-1:raise ArithmeticTrap('overflow')
    q=abs(a)//abs(b)
    return -q if (a<0)!=(b<0) else q


def operation(op,a,b):
    if op=='/':return quotient(a,b)
    if op=='%':return a-quotient(a,b)*b
    if not 0<=b<=63:raise ArithmeticTrap('invalid_shift')
    if op=='<<':return checked(a*2**b)
    if op=='>>':return a//2**b
    raise ValueError(op)


@dataclass(frozen=True)
class Case:
    name:str
    args:tuple
    result:int|bool|str


@dataclass(frozen=True)
class StaticCase:
    name:str
    expr:str
    result:int
    mutant_expr:str
    mutant_result:int
    op:str


def signed(n):return str(n) if n>=0 else f'({n})'

def same(a,b):return type(a) is type(b) and a==b

def sha(data):return hashlib.sha256(data).hexdigest()

def structural(raw):return [b' '.join(x.split()[:2]+x.split()[4:]) if x.startswith(b'fn ') else x for x in raw.splitlines()]


def static_corpus():
    good=[];bad=[];i=0
    for op in ('/','%','<<','>>'):
        domains=(EDGES,EDGES) if op in ('/','%') else (EDGES,COUNTS+(-1,64,65,MAX))
        for a,b in itertools.product(*domains):
            expr=f'{signed(a)} {op} {signed(b)}'
            try:r=operation(op,a,b)
            except ArithmeticTrap as exc:bad.append((expr,str(exc)));continue
            # Mutate division to remainder and representable left shifts to
            # arithmetic right shifts on the same inputs; both remain admitted.
            changed={'/':'%','<<':'>>'}.get(op,op)
            mexpr=f'{signed(a)} {changed} {signed(b)}';mr=operation(changed,a,b)
            good.append(StaticCase('f'+str(i),expr,r,mexpr,mr,op));i+=1
    extra=[('2 * 3 << 1',12),('1 + 2 << 3',17),('64 >> 1 * 2',64),
           ('-7 / 3 % 2',0),('(-7 % 3) << 1',-2),('(-7 >> 1) & 3',0),
           ('(2 + 3) << 1',10),('^(-1) << 63',0),('1 << 2 + 3',7),
           ('(-9223372036854775808) >> 63',-1),('(-1) << 63',MIN),
           ('(9223372036854775807 / 2) << 1',MAX-1)]
    for expr,r in extra:
        good.append(StaticCase('f'+str(i),expr,r,expr,r,'precedence'));i+=1
    return good,bad


def batch_source(rows,mutant=False):
    return 'package main\n'+''.join(f'func {r.name}() int64 {{ return {r.mutant_expr if mutant else r.expr} }}\n' for r in rows)+'func main() int64 { return 0 }\n'


def chunks(rows,size=100):
    for start in range(0,len(rows),size):yield rows[start:start+size]


def invoke(argv,cwd,*,reject=False):
    p=subprocess.run([str(x) for x in argv],cwd=cwd,capture_output=True,timeout=180)
    if reject:
        if p.returncode==0 or p.stdout or not p.stderr:raise AssertionError(f'not clean refusal: {argv} {p.returncode} {p.stdout[:200]!r} {p.stderr[:500]!r}')
        return p.stderr
    if p.returncode or p.stderr:raise AssertionError(f'{argv}: {p.returncode} {p.stdout[:200]!r} {p.stderr[:1000]!r}')
    return p.stdout


def value(report):
    if report.get('profile')!='genesis-typed-vm-v1':raise ValueError(f'wrong VM profile {report}')
    if report.get('outcome')=='trapped':return report['trap']['kind']
    if report.get('outcome')!='returned':raise ValueError(f'bad VM outcome {report}')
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


GO_DYNAMIC_BAD=[
 'func f(a int64) int64 {return a/1}', 'func f(a int64) int64 {return 1/a}',
 'func f(a int64) int64 {return a%1}', 'func f(a int64) int64 {return 1%a}',
 'func f(a int64) int64 {return a<<0}', 'func f(a int64) int64 {return 1<<a}',
 'func f(a int64) int64 {return a>>0}', 'func f(a int64) int64 {return 1>>a}',
 'func f(a int64) int64 {var x int64=2;return x/1}',
 'func id(a int64) int64 {return a}; func f(a int64) int64 {return id(a)<<1}',
 'func f(a int64) bool {return false&&(1/0==0)}',
 'func f(a int64) int64 {if true {return 0}else{return 1<<64}}',
 'func f(a int64) int64 {return 0*(9223372036854775807<<1)}',
 'func f(a int64) int64 {return ((-9223372036854775808)/(-1))%1}',
 'func f(a int64) int64 {return (1<<64)&0}',
]

TUPLE='''int choose(int a,int b,bool flag){if(flag){return a;}else{return b;}}
int takefirst(int a,int b){Tuple<int,int> t=(a,b);return t.0;}
int swappedcall(int a,int b){Tuple<int,int> t=(a,b);return takefirst(t.0,t.1);}
int pair(int x,int y){Tuple<int,int> t=(x+1,y);return t.0+t.1;}
int ordered(int x,int y){Tuple<int,int> t=(x/y,x<<y);return 42;}
int unused(int x,int y){Tuple<int,int> t=(x,x/y);return t.0;}
bool fieldbool(int x,bool b){Tuple<int,bool> t=(x,b);return t.1;}
bool lazyfield(bool a,int x,int y){Tuple<bool,int> t=(a,x);return t.0&&(t.1/y>0);}
int localpick(int a,int b,bool c){Tuple<int,bool,int> t=(a,c,b);int z=t.0;if(t.1){return z;}else{return t.2;}}
int callprojection(int a,int b,bool c){Tuple<int,bool,int> t=(a,c,b);return choose(t.0,t.2,t.1);}
int nestedlocals(int a,int b,bool c){Tuple<int,bool> t=(a,c);Tuple<int,bool> u=(t.0^b,!t.1);if(u.1){return u.0;}else{return t.0;}}
int eight(int a,int b,bool f){Tuple<int,bool,int,bool,int,bool,int,bool> t=(a,f,b,!f,a,b==a,b,f);if(t.7){return t.0;}else{return t.6;}}
int main(){return takefirst(42,17);}
'''
MONOMORPH='''int choose(int a,int b,bool flag){if(flag){return a;}else{return b;}}
int takefirst(int a,int b){int v0=a;int v1=b;return v0;}
int swappedcall(int a,int b){int v0=a;int v1=b;return takefirst(v0,v1);}
int pair(int x,int y){int v0=x+1;int v1=y;return v0+v1;}
int ordered(int x,int y){int v0=x/y;int v1=x<<y;return 42;}
int unused(int x,int y){int v0=x;int v1=x/y;return v0;}
bool fieldbool(int x,bool b){int v0=x;bool v1=b;return v1;}
bool lazyfield(bool a,int x,int y){bool v0=a;int v1=x;return v0&&(v1/y>0);}
int localpick(int a,int b,bool c){int v0=a;bool v1=c;int v2=b;int z=v0;if(v1){return z;}else{return v2;}}
int callprojection(int a,int b,bool c){int v0=a;bool v1=c;int v2=b;return choose(v0,v2,v1);}
int nestedlocals(int a,int b,bool c){int v0=a;bool v1=c;int v2=v0^b;bool v3=!v1;if(v3){return v2;}else{return v0;}}
int eight(int a,int b,bool f){int v0=a;bool v1=f;int v2=b;bool v3=!f;int v4=a;bool v5=b==a;int v6=b;bool v7=f;if(v7){return v0;}else{return v6;}}
int main(){return takefirst(42,17);}
'''
SMALL=(MIN,MIN+1,-1,0,1,MAX-1,MAX)
BOOL=(False,True)


def tuple_oracle(name,args,mutant=False):
    try:
        if name=='choose':a,b,f=args;return a if f else b
        if name in ('takefirst','swappedcall'):return args[1] if mutant else args[0]
        if name=='pair':x,y=args;return checked(checked(x+1)+y)
        if name=='ordered':x,y=args;quotient(x,y);operation('<<',x,y);return 42
        if name=='unused':x,y=args;quotient(x,y);return x
        if name=='fieldbool':return args[1]
        if name=='lazyfield':a,x,y=args;return a and quotient(x,y)>0
        if name in ('localpick','callprojection','eight'):a,b,c=args;return a if c else b
        if name=='nestedlocals':a,b,c=args;return a if c else a^b
        if name=='main':return 17 if mutant else 42
    except ArithmeticTrap as exc:return str(exc)
    raise ValueError(name)


def tuple_cases():
    sigs={'choose':(SMALL,SMALL,BOOL),'takefirst':(SMALL,SMALL),'swappedcall':(SMALL,SMALL),
          'pair':(SMALL,SMALL),'ordered':(SMALL,SMALL),'unused':(SMALL,SMALL),
          'fieldbool':(SMALL,BOOL),'lazyfield':(BOOL,SMALL,SMALL),'localpick':(SMALL,SMALL,BOOL),
          'callprojection':(SMALL,SMALL,BOOL),'nestedlocals':(SMALL,SMALL,BOOL),'eight':(SMALL,SMALL,BOOL),'main':()}
    return [Case(n,a,tuple_oracle(n,a)) for n,ds in sigs.items() for a in itertools.product(*ds)]


def tuple_representative(rows):
    result=[]
    for name in dict.fromkeys(r.name for r in rows):
        group=[r for r in rows if r.name==name]
        indices={0,len(group)//2,len(group)-1}
        changed=[i for i,r in enumerate(group) if not same(r.result,tuple_oracle(r.name,r.args,True))]
        if changed:indices.update((changed[0],changed[-1]))
        for trap in ('overflow','division_by_zero','invalid_shift'):
            index=next((i for i,r in enumerate(group) if r.result==trap),None)
            if index is not None:indices.add(index)
        result.extend(group[i] for i in sorted(indices))
    return result


def tuple_mutant(source,mono=False):
    marker='int takefirst(int a,int b){int v0=a;int v1=b;' if mono else 'int takefirst(int a,int b){Tuple<int,int> t=(a,b);'
    replacement='int takefirst(int a,int b){int v0=b;int v1=a;' if mono else 'int takefirst(int a,int b){Tuple<int,int> t=(b,a);'
    if source.count(marker)!=1:raise ValueError('mutation marker absent')
    return source.replace(marker,replacement,1)


TUPLE_BAD=[
 'int f(Tuple<int,bool> t){return t.0;} int main(){return 0;}',
 'Tuple<int,bool> f(int a){return (a,true);} int main(){return 0;}',
 'int main(){Tuple<int,bool> t=(1,true);Tuple<int,bool> u=t;return u.0;}',
 'int main(){mut Tuple<int,bool> t=(1,true);return t.0;}',
 'int main(){Tuple<Tuple<int,bool>,int> t=((1,true),2);return 0;}',
 'int main(){return (1,true).0;}',
 'int main(){Tuple<int,bool> t=(1,true);return t.2;}',
 'int main(){Tuple<int,bool> t=(1,true);return t.1;}',
 'int main(){Tuple<int,bool> t=(true,1);return 0;}',
 'int main(){Tuple<int,bool> t=(1,2);return 0;}',
 'int main(){Tuple<int,bool> t=(1,true,2);return 0;}',
 'int main(){Tuple<int,bool> t=(1,);return 0;}',
 'int main(){Tuple<int,bool> t=(1,true);t.0=2;return t.0;}',
 'int main(){Tuple<int,bool> t=(1,true);int t=2;return 0;}',
 'int main(){int x=t.0;Tuple<int,bool> t=(1,true);return x;}',
 'int main(){if(true){Tuple<int,bool> t=(1,true);return t.0;}else{return 0;}}',
 'int main(){Tuple<int,bool> t=(1,true);if(true){return 0;}else{return t.2;}}',
 'T id<T>(T a){return a;} int main(){Tuple<int,bool> t=(1,true);return id::<int>(t.0);}',
 'int main(){Tuple<int,int,int,int,int,int,int,int,int> t=(1,2,3,4,5,6,7,8,9);return t.0;}',
 'int main(){Tuple<int,bool> t=(1,true);int x=1;return x.0;}',
]


def vm_report(binary,path,row,trace=128):
    flags=['--function',row.name,'--trace',str(trace)]
    for a in row.args:flags.extend(['--arg',str(a).lower()])
    return json.loads(invoke([binary,'typed','run',path,*flags],path.parent))


def trace_before(report):
    return [(e['function'],e['pc'],e['op'],e['fuel_used']) for e in report['trace'] if e['phase']=='before']


def qualify(binary,reference,cc='cc',rustc='rustc',go=None,skip_reexports=False,reference_supports_flat_and_static_go=False,candidate_supports_nested_tuples=False,reference_supports_nested_tuples=False,candidate_supports_known_go_locals=False,reference_supports_known_go_locals=False):
    binary=binary.resolve(strict=True);reference=reference.resolve(strict=True)
    if not go:raise ValueError('Go compiler required for native original source')
    counts=collections.Counter();observations={};good,bad=static_corpus();trows=tuple_cases();tsub=tuple_representative(trows)
    def check(ok,category,detail):
        if not ok:raise AssertionError(f'{category}: {detail}')
        counts[category]+=1
    with tempfile.TemporaryDirectory(prefix='dur-ir8-static-tuple-') as tmp:
        root=Path(tmp)
        def run(*args,exe=binary,reject=False):return invoke([exe,*args],root,reject=reject)
        def typed(*args,exe=binary,reject=False):return run('typed',*args,exe=exe,reject=reject)
        # Prior compiler must not accept new source features. Existing exact Go
        # mixed import and typed signed source remain byte-identical.
        baseline=root/'baseline.go';baseline.write_text('package main\nfunc main() int64 {return 6/2}\n')
        prior_tuple=root/'baseline.dur';prior_tuple.write_text(TUPLE)
        if reference_supports_flat_and_static_go:
            previous=typed('import-source',baseline,'--from','go',exe=reference)
            check(previous==typed('import-source',baseline,'--from','go'),'baseline','previous static quotient source exact')
            previous_go=root/'previous-static.dur';previous_go.write_bytes(previous)
            for path,label in [(prior_tuple,'flat tuple'),(previous_go,'static Go')]:
                for args in [('ir',path),('run',path),*[('convert',path,'--to',x) for x in ('c','rust','python','go')]]:
                    check(typed(*args)==typed(*args,exe=reference),'baseline','previous '+label+' exact '+args[0])
        else:
            typed('import-source',baseline,'--from','go',exe=reference,reject=True);check(True,'baseline','prior static quotient refused')
            typed('ir',prior_tuple,exe=reference,reject=True);check(True,'baseline','prior tuple lowering refused')
        import acceptance26 as previousqa
        baseline.write_text(previousqa.GO,encoding='ascii');previous=typed('import-source',baseline,'--from','go',exe=reference);current=typed('import-source',baseline,'--from','go')
        check(previous==current,'old-go','previous mixed source exact');old_dur=root/'previous-go.dur';old_dur.write_bytes(current)
        for args in [('ir',old_dur),('run',old_dur),*[('convert',old_dur,'--to',x) for x in ('c','rust','python','go')]]:
            check(typed(*args)==typed(*args,exe=reference),'old-go',args[0])
        def compare(route,name,vals,selected,original,expect):
            desired={i for i,(a,b) in enumerate(zip(original,expect)) if not same(a,b)}
            diff={i for i,(a,b) in enumerate(zip(original,vals)) if not same(a,b)}
            wrong={i for i,(a,b) in enumerate(zip(expect,vals)) if not same(a,b)}
            check(len(vals)==len(selected) and diff==desired and not wrong,'equivalence',(name,sorted(wrong)[:10],sorted(diff^desired)[:10]))
            prior=route.get(name,{'tested':0,'expected_mismatches':0,'mismatches':0,'unexpected':[]})
            route[name]={'tested':prior['tested']+len(vals),'expected_mismatches':prior['expected_mismatches']+len(desired),'mismatches':prior['mismatches']+len(diff),'unexpected':[]}
        # Separate real Go compilation (source bodies unchanged) for each
        # bounded batch; reuse only the local native Go compiler cache.
        import acceptance24 as oldqa
        shared=root/'go-native';shared.mkdir()
        for mutation in (False,True):
            route={}
            for i,batch in enumerate(chunks(good)):
                wd=root/f'go-{int(mutation)}-{i}';wd.mkdir()
                source=batch_source(batch,mutation);foreign=wd/'original.go';foreign.write_text(source,encoding='ascii');before=foreign.read_bytes()
                imported=wd/'imported.dur';out=typed('import-source',foreign,'--from','go');typed('import-source',foreign,'--from','go','--out',imported)
                check(imported.read_bytes()==out and foreign.read_bytes()==before,'go-import','stdout/file and source unchanged')
                if reference_supports_flat_and_static_go:
                    check(typed('import-source',foreign,'--from','go',exe=reference)==out,'previous-static-go','batch import exact')
                    for args in [('ir',imported),('run',imported),*[('convert',imported,'--to',x) for x in ('c','rust','python','go')]]:
                        check(typed(*args)==typed(*args,exe=reference),'previous-static-go','batch '+args[0]+' exact')
                ir=wd/'source.durir';ir.write_bytes(typed('ir',imported));check(ir.read_bytes().startswith(b'DURIR 8 i64-bool-checked\n') and typed('ir',ir)==ir.read_bytes(),'go-wire','canonical IR')
                recovered=wd/'restored.dur';typed('recover',ir,'--out',recovered);check(structural(typed('ir',recovered))==structural(ir.read_bytes()),'go-recovery','exact IR8 structure')
                rows=[Case(r.name,(),r.result) for r in batch];orig=[r.result for r in batch];expect=[r.mutant_result if mutation else r.result for r in batch]
                native=oldqa.native_observations(shared,source,'go',[(r.name,(),r.result) for r in batch],go)
                compare(route,'native_original_go',native,rows,orig,expect)
                for path,name in [(imported,'vm_source'),(ir,'vm_ir'),(recovered,'vm_recovered')]:
                    compare(route,name,[vm(binary,path,row) for row in rows],rows,orig,expect)
                if not skip_reexports and i==0:
                    # First batch contains all selected static division edge rows;
                    # additional representative expression batch exercised below.
                    pass
            if not skip_reexports:
                # Representative reexport fixture: first/mid/last and first/last
                # mutation witness from each operation and precedence cluster.
                selected=[]
                for op in dict.fromkeys(r.op for r in good):
                    group=[r for r in good if r.op==op];indices={0,len(group)//2,len(group)-1}
                    changed=[i for i,r in enumerate(group) if r.result!=r.mutant_result]
                    if changed:indices.update((changed[0],changed[-1]))
                    selected.extend(group[i] for i in sorted(indices))
                wd=root/('go-reexport-mutant' if mutation else 'go-reexport-positive');wd.mkdir();foreign=wd/'source.go';foreign.write_text(batch_source(selected,mutation),encoding='ascii')
                imported=wd/'source.dur';imported.write_bytes(typed('import-source',foreign,'--from','go'));ir=wd/'source.durir';ir.write_bytes(typed('ir',imported))
                rows=[Case(r.name,(),r.result) for r in selected];orig=[r.result for r in selected];expect=[r.mutant_result if mutation else r.result for r in selected]
                sys.path.insert(0,str(Path(__file__).resolve().parents[1]));import trinity_ir8 as tr
                original_fns=tr.BOOL_FNS;tr.BOOL_FNS=set()
                try:
                    for target in ('c','rust','python','go'):
                        compare(route,'native_reexport_'+target,tr.native_results(binary,ir,rows,target,cc,rustc,go),rows,orig,expect)
                finally:tr.BOOL_FNS=original_fns
            observations['go-mutant' if mutation else 'go-positive']=route
        # Static operation refused if an intermediate is not representable or
        # would trap. No rejected source compiled/executed natively.
        badfile=root/'bad.go';dest=root/'bad.dur'
        for expr,kind in bad:
            source=f'package main\nfunc main() int64 {{ return {expr} }}\n';badfile.write_text(source,encoding='ascii')
            typed('import-source',badfile,'--from','go','--out',dest,reject=True);check(not dest.exists() and badfile.read_text()==source,'go-static-refusal',(expr,kind))
        admitted_local='func f(a int64) int64 {var x int64=2;return x/1}'
        for body in GO_DYNAMIC_BAD:
            source='package main\n'+body+'\nfunc main() int64 {return 0}\n';badfile.write_text(source,encoding='ascii')
            if candidate_supports_known_go_locals and body==admitted_local:
                current=typed('import-source',badfile,'--from','go')
                if reference_supports_known_go_locals:
                    check(current==typed('import-source',badfile,'--from','go',exe=reference),'known-go-baseline','prior local import exact')
                else:
                    typed('import-source',badfile,'--from','go',exe=reference,reject=True);check(True,'known-go-baseline','prior local refusal')
                wd=root/'known-go-admitted';wd.mkdir();d=wd/'source.dur';d.write_bytes(current);ir=wd/'source.durir';ir.write_bytes(typed('ir',d));rest=wd/'restored.dur';typed('recover',ir,'--out',rest)
                row=Case('f',(7,),2);native=oldqa.native_observations(wd,source,'go',[(row.name,row.args,row.result)],go)
                check(native==[2] and all(vm(binary,p,row)==2 for p in (d,ir,rest)) and structural(typed('ir',rest))==structural(ir.read_bytes()),'known-go-admitted','new native and three VM routes')
            else:
                typed('import-source',badfile,'--from','go','--out',dest,reject=True);check(not dest.exists(),'go-dynamic-refusal',body)
        # Typed immutable tuple projection is source-level flattening. Compare
        # independent handwritten scalar lowering, then actual VM/fuel/trace.
        for mutation in (False,True):
            wd=root/('tuple-mutant' if mutation else 'tuple-positive');wd.mkdir()
            src=wd/'source.dur';src.write_text(tuple_mutant(TUPLE) if mutation else TUPLE,encoding='ascii')
            if reference_supports_flat_and_static_go:
                for args in [('ir',src),('run',src),*[('convert',src,'--to',x) for x in ('c','rust','python','go')]]:
                    check(typed(*args)==typed(*args,exe=reference),'previous-flat-tuple','exact '+args[0])
            mono=wd/'scalar.dur';mono.write_text(tuple_mutant(MONOMORPH,True) if mutation else MONOMORPH,encoding='ascii')
            ir=wd/'source.durir';ir.write_bytes(typed('ir',src));check(ir.read_bytes().startswith(b'DURIR 8 i64-bool-checked\n') and typed('ir',ir)==ir.read_bytes(),'tuple-wire','canonical IR8')
            check(structural(typed('ir',mono))==structural(ir.read_bytes()),'tuple-monomorph','independent scalar op structure')
            restored=wd/'restored.dur';typed('recover',ir,'--out',restored);check(structural(typed('ir',restored))==structural(ir.read_bytes()),'tuple-recovery','exact scalar canonical structure')
            original=[r.result for r in trows];expect=[tuple_oracle(r.name,r.args,mutation) for r in trows];route={};values=[[],[],[],[]]
            for row in trows:
                reports=[vm_report(binary,path,row) for path in (src,ir,mono,restored)]
                check(reports[0]==reports[1],'tuple-wire-trace',(row.name,row.args))
                for i,report in enumerate(reports):
                    values[i].append(value(report));check(report['fuel_used']==reports[0]['fuel_used'] and trace_before(report)==trace_before(reports[0]),'tuple-fuel-trace',(row.name,row.args,i))
                check(not reports[0]['trace_truncated'],'tuple-trace-complete',(row.name,row.args))
            for name,vals in zip(('vm_source','vm_ir','vm_scalar_monomorph','vm_recovered'),values):compare(route,name,vals,trows,original,expect)
            if not skip_reexports:
                sys.path.insert(0,str(Path(__file__).resolve().parents[1]));import trinity_ir8 as tr
                original_fns=tr.BOOL_FNS;tr.BOOL_FNS={'fieldbool','lazyfield'}
                try:
                    for target in ('c','rust','python','go'):
                        vals=tr.native_results(binary,ir,tsub,target,cc,rustc,go)
                        orig=[r.result for r in tsub];want=[tuple_oracle(r.name,r.args,mutation) for r in tsub]
                        def collapse(x):return 'arithmetic_trap' if type(x) is str else x
                        compare(route,'native_'+target,vals,tsub,[collapse(x) for x in orig],[collapse(x) for x in want])
                finally:tr.BOOL_FNS=original_fns
            observations[wd.name]=route
        badtuple=root/'bad-tuple.dur'
        admitted='int main(){Tuple<Tuple<int,bool>,int> t=((1,true),2);return 0;}'
        for source in TUPLE_BAD:
            badtuple.write_text(source,encoding='ascii')
            if candidate_supports_nested_tuples and source==admitted:
                current=typed('ir',badtuple)
                if reference_supports_nested_tuples:
                    check(current==typed('ir',badtuple,exe=reference),'nested-baseline','previous nested tuple exact')
                else:
                    typed('ir',badtuple,exe=reference,reject=True);check(True,'nested-baseline','prior nested tuple refusal')
                wire=root/'nested-admitted.durir';wire.write_bytes(current);rec=root/'nested-admitted-restored.dur';typed('recover',wire,'--out',rec)
                check(structural(typed('ir',rec))==structural(current) and all(vm(binary,p,Case('main',(),0))==0 for p in (badtuple,wire,rec)),'nested-admitted','new tuple source/IR/recovered')
            else:
                typed('ir',badtuple,'--out',dest,reject=True);check(not dest.exists(),'tuple-refusal',source)
    return {'binary_sha256':sha(binary.read_bytes()),'reference_sha256':sha(reference.read_bytes()),'counts':dict(counts),
            'go_static_vectors':len(good),'tuple_vectors':len(trows),'tuple_reexport_vectors':len(tsub),'observations':observations,'proof':False}


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--dur',type=Path,required=True);p.add_argument('--reference',type=Path,required=True)
    p.add_argument('--cc',default='cc');p.add_argument('--rustc',default='rustc');p.add_argument('--go',required=True);p.add_argument('--skip-reexports',action='store_true');p.add_argument('--reference-supports-flat-and-static-go',action='store_true',help='reference admits flat tuple and static Go; compare exact bytes');p.add_argument('--candidate-supports-nested-tuples',action='store_true');p.add_argument('--reference-supports-nested-tuples',action='store_true');p.add_argument('--candidate-supports-known-go-locals',action='store_true');p.add_argument('--reference-supports-known-go-locals',action='store_true');p.add_argument('--report',type=Path)
    args=p.parse_args();result=qualify(args.dur,args.reference,args.cc,args.rustc,args.go,args.skip_reexports,args.reference_supports_flat_and_static_go,args.candidate_supports_nested_tuples,args.reference_supports_nested_tuples,args.candidate_supports_known_go_locals,args.reference_supports_known_go_locals);text=json.dumps(result,sort_keys=True,indent=2)+'\n'
    if args.report:
        with args.report.open('x') as file:file.write(text)
    print(text,end='')
if __name__=='__main__':main()
