#!/usr/bin/env python3
"""Independent explicit named record differential on scalar-erased IR8."""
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
EDGES=(MIN,MIN+1,-1,0,1,MAX-1,MAX)
BOOL=(False,True)

NESTED='''struct Pair{int first;int second;bool flag;}
struct Triple{int later;int first;int middle;}
struct Toggle{bool flag;int value;}
int choose(int a,int b,bool c){if(c){return a;}else{return b;}}
int takefirst(int a,int b,bool c){Pair r=Pair{flag:c,second:b,first:a};return r.first;}
int callfirst(int a,int b,bool c){Pair r=Pair{second:b,first:a,flag:c};return takefirst(r.first,r.second,r.flag);}
int pair(int x,int y){Pair r=Pair{flag:true,first:x+1,second:y};return r.first+r.second;}
int ordered(int x,int y){Triple r=Triple{middle:x/y,first:x<<y,later:x+1};return 42;}
int unused(int x,int y){Pair r=Pair{second:x/y,flag:false,first:x};return r.first;}
bool fieldbool(int x,bool b){Toggle r=Toggle{value:x,flag:b};return r.flag;}
bool lazyfield(bool a,int x,int y){Pair r=Pair{flag:a,second:y,first:x};return r.flag&&(r.first/r.second>0);}
int selectpair(int a,int b,bool c){Pair r=Pair{second:b,first:a,flag:c};if(r.flag){return r.first;}else{return r.second;}}
int depththree(int a,int b,bool c,bool d){Pair r=Pair{first:a,second:b,flag:c};Toggle s=Toggle{flag:d,value:r.second};if(r.flag&&s.flag){return r.first;}else{return s.value;}}
int nestedlocals(int a,int b,bool c){Pair r=Pair{flag:c,first:a,second:b};Toggle s=Toggle{value:r.first^r.second,flag:!r.flag};if(s.flag){return s.value;}else{return r.first;}}
int callprojection(int a,int b,bool c){Pair r=Pair{second:b,flag:c,first:a};return choose(r.first,r.second,r.flag);}
int main(){return takefirst(42,17,true);}
'''
MONOMORPH='''int choose(int a,int b,bool c){if(c){return a;}else{return b;}}
int takefirst(int a,int b,bool c){bool v0=c;int v1=b;int v2=a;return v2;}
int callfirst(int a,int b,bool c){int v0=b;int v1=a;bool v2=c;return takefirst(v1,v0,v2);}
int pair(int x,int y){bool v0=true;int v1=x+1;int v2=y;return v1+v2;}
int ordered(int x,int y){int v0=x/y;int v1=x<<y;int v2=x+1;return 42;}
int unused(int x,int y){int v0=x/y;bool v1=false;int v2=x;return v2;}
bool fieldbool(int x,bool b){int v0=x;bool v1=b;return v1;}
bool lazyfield(bool a,int x,int y){bool v0=a;int v1=y;int v2=x;return v0&&(v2/v1>0);}
int selectpair(int a,int b,bool c){int v0=b;int v1=a;bool v2=c;if(v2){return v1;}else{return v0;}}
int depththree(int a,int b,bool c,bool d){int v0=a;int v1=b;bool v2=c;bool v3=d;int v4=v1;if(v2&&v3){return v0;}else{return v4;}}
int nestedlocals(int a,int b,bool c){bool v0=c;int v1=a;int v2=b;int v3=v1^v2;bool v4=!v0;if(v4){return v3;}else{return v1;}}
int callprojection(int a,int b,bool c){int v0=b;bool v1=c;int v2=a;return choose(v2,v0,v1);}
int main(){return takefirst(42,17,true);}
'''

@dataclass(frozen=True)
class Case:
    name:str
    args:tuple
    result:int|bool|str

class Trap(Exception):pass

def same(a,b):return type(a) is type(b) and a==b

def sha(data):return hashlib.sha256(data).hexdigest()

def structural(raw):return [b' '.join(x.split()[:2]+x.split()[4:]) if x.startswith(b'fn ') else x for x in raw.splitlines()]


def checked(n):
    if n<MIN or n>MAX:raise Trap('overflow')
    return n


def quotient(a,b):
    if b==0:raise Trap('division_by_zero')
    if a==MIN and b==-1:raise Trap('overflow')
    q=abs(a)//abs(b)
    return -q if (a<0)!=(b<0) else q


def shift(a,b):
    if not 0<=b<=63:raise Trap('invalid_shift')
    return checked(a*2**b)


def oracle(name,args,mutant=False):
    try:
        if name=='choose':a,b,c=args;return a if c else b
        if name in ('takefirst','callfirst'):return args[1] if mutant else args[0]
        if name=='pair':a,b=args;return checked(checked(a+1)+b)
        if name=='ordered':a,b=args;quotient(a,b);shift(a,b);checked(a+1);return 42
        if name=='unused':a,b=args;quotient(a,b);return a
        if name=='fieldbool':return args[1]
        if name=='lazyfield':a,b,c=args;return a and quotient(b,c)>0
        if name in ('selectpair','callprojection'):a,b,c=args;return a if c else b
        if name=='depththree':a,b,c,d=args;return a if c and d else b
        if name=='nestedlocals':a,b,c=args;return a if c else a^b
        if name=='main':return 17 if mutant else 42
    except Trap as exc:return str(exc)
    raise ValueError(name)


def cases():
    sigs={'choose':(EDGES,EDGES,BOOL),'takefirst':(EDGES,EDGES,BOOL),'callfirst':(EDGES,EDGES,BOOL),
          'pair':(EDGES,EDGES),'ordered':(EDGES,EDGES),'unused':(EDGES,EDGES),'fieldbool':(EDGES,BOOL),
          'lazyfield':(BOOL,EDGES,EDGES),'selectpair':(EDGES,EDGES,BOOL),'depththree':(EDGES,EDGES,BOOL,BOOL),
          'nestedlocals':(EDGES,EDGES,BOOL),'callprojection':(EDGES,EDGES,BOOL),'main':()}
    return [Case(n,a,oracle(n,a)) for n,ds in sigs.items() for a in itertools.product(*ds)]


def representative(rows):
    result=[]
    for name in dict.fromkeys(r.name for r in rows):
        group=[r for r in rows if r.name==name];indices={0,len(group)//2,len(group)-1}
        changed=[i for i,r in enumerate(group) if not same(r.result,oracle(r.name,r.args,True))]
        if changed:indices.update((changed[0],changed[-1]))
        for trap in ('overflow','division_by_zero','invalid_shift'):
            index=next((i for i,r in enumerate(group) if r.result==trap),None)
            if index is not None:indices.add(index)
        result.extend(group[i] for i in sorted(indices))
    return result


def mutant(source,mono=False):
    marker='bool v0=c;int v1=b;int v2=a;return v2;' if mono else 'Pair r=Pair{flag:c,second:b,first:a};return r.first;'
    replacement='bool v0=c;int v1=a;int v2=b;return v2;' if mono else 'Pair r=Pair{flag:c,second:a,first:b};return r.first;'
    if source.count(marker)!=1:raise ValueError('mutation marker absent')
    return source.replace(marker,replacement,1)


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
    return json.loads(invoke([binary,'typed','run',path,*flags],path.parent))


def trace_before(report):return [(e['function'],e['pc'],e['op'],e['fuel_used']) for e in report['trace'] if e['phase']=='before']


def record_bound(count):
    types=''.join(f'struct R{i}{{int item;}}' for i in range(count))
    body=''.join(f'R{i} r{i}=R{i}{{item:{i}}};' for i in range(count))
    return types+'int main(){'+body+f'return r{count-1}.item;'+'}'

def field_bound(count):
    return 'struct R{'+''.join(f'int f{i};' for i in range(count))+'} int main(){R r=R{'+','.join(f'f{i}:{i}' for i in reversed(range(count)))+'};return r.f0;}'

NESTED_BAD=[
 'struct R{int a;bool b;} int main(){R r=R{b:true,a:false};return 0;}',
 'struct R{int a;bool b;} int main(){R r=R{a:1};return 0;}',
 'struct R{int a;} int main(){R r=R{a:1,a:2};return 0;}',
 'struct R{int a;} int main(){R r=R{a:1};return r.nope;}',
 'struct R{int a;} int main(){R r=R{a:1};r.a=3;return r.a;}',
 'struct R{int a;} int main(){mut R r=R{a:1};return r.a;}',
 'struct R{int a;} int main(){R r=R{a:1};R s=r;return s.a;}',
 'struct R{int a;} int main(){R r=R{a:1};return r;}',
 'struct R{int a;} int f(R r){return r.a;} int main(){R r=R{a:1};return f(r);}',
 'struct R{int a;} R f(){return R{a:1};} int main(){R r=f();return r.a;}',
 'struct R{int a;} int main(){R r=R{a:1};return (R{a:2}).a;}',
 'struct R{int a;} struct S{R inner;} int main(){R r=R{a:1};S s=S{inner:R{a:2}};return r.a;}',
 'struct R{int a;} struct U{bool b;} int main(){R r=R{a:1};return r.a;}',
 'struct R{int a;} int main(){auto r=R{a:1};return r.a;}',
 'struct R{int a;} int main(){int genesis_record_1_0=1;R r=R{a:2};return r.a;}',
 'struct R{int a;} int main(){R r=R{a:1};int genesis_record_0_0=2;return r.a;}',
 'struct R{int a;} int main(){R r=R{a:1};Tuple<int> t=(1,);return r.a+t.0;}',
 'struct R<T>{T a;} int main(){R<int> r=R<int>{a:1};return r.a;}',
 'struct R{int a;} T id<T>(T a){return a;} int main(){R r=R{a:1};return id::<int>(r.a);}',
 'struct R{int a;} int main(){R r=R{a:1};if(true){return r.a;}else{return r.nope;}}',
 'struct R{int a;} int main(){if(true){R r=R{a:1};return r.a;}else{return 0;}}',
 'struct R{int a;} struct S{int x;} int main(){R r=S{x:1};return 0;}',
 'struct R{int a;} int main(){R r=R{a:r.a};return 0;}',
]

def qualify(binary,reference,cc='cc',rustc='rustc',go=None,skip_native=False,reference_supports_records=False):
    binary=binary.resolve(strict=True);reference=reference.resolve(strict=True)
    counts=collections.Counter();observations={};rows=cases();subset=representative(rows)
    def check(ok,category,detail):
        if not ok:raise AssertionError(f'{category}: {detail}')
        counts[category]+=1
    with tempfile.TemporaryDirectory(prefix='dur-ir8-record-') as tmp:
        root=Path(tmp)
        def typed(*args,exe=binary,reject=False):return invoke([exe,'typed',*args],root,reject=reject)
        old=root/'previous-shapes.dur'
        import acceptance28 as prev
        import acceptance29 as previous
        for source in (prev.TUPLE,previous.NESTED,previous.MONOMORPH):
            old.write_text(source,encoding='ascii')
            for args in [('ir',old),('run',old),*[('convert',old,'--to',x) for x in ('c','rust','python','go')]]:
                check(typed(*args)==typed(*args,exe=reference),'old-profile-bytes',args[0])
        old.write_text(NESTED,encoding='ascii')
        if reference_supports_records:
            for args in [('ir',old),('run',old),*[('convert',old,'--to',x) for x in ('c','rust','python','go')]]:
                check(typed(*args)==typed(*args,exe=reference),'prior-record-bytes',args[0])
        else:typed('ir',old,exe=reference,reject=True);check(True,'baseline','prior record refusal')
        def compare(route,name,vals,selected,mutation,collapsed=False):
            def collapse(x):return 'arithmetic_trap' if collapsed and type(x) is str else x
            orig=[collapse(r.result) for r in selected];expect=[collapse(oracle(r.name,r.args,mutation)) for r in selected]
            desired={i for i,(a,b) in enumerate(zip(orig,expect)) if not same(a,b)}
            diff={i for i,(a,b) in enumerate(zip(orig,vals)) if not same(a,b)}
            wrong={i for i,(a,b) in enumerate(zip(expect,vals)) if not same(a,b)}
            check(len(vals)==len(selected) and diff==desired and not wrong,'equivalence',(name,sorted(wrong)[:10],sorted(diff^desired)[:10]))
            route[name]={'tested':len(vals),'expected_mismatches':len(desired),'mismatches':len(diff),'unexpected':[]}
        for mutation in (False,True):
            wd=root/('mutant' if mutation else 'positive');wd.mkdir()
            src=wd/'source.dur';src.write_text(mutant(NESTED) if mutation else NESTED,encoding='ascii')
            mono=wd/'scalar.dur';mono.write_text(mutant(MONOMORPH,True) if mutation else MONOMORPH,encoding='ascii')
            ir=wd/'source.durir';ir.write_bytes(typed('ir',src));check(ir.read_bytes().startswith(b'DURIR 8 i64-bool-checked\n') and typed('ir',ir)==ir.read_bytes(),'wire','canonical IR8')
            check(structural(typed('ir',mono))==structural(ir.read_bytes()),'monomorph','independent scalar op structure')
            restored=wd/'restored.dur';typed('recover',ir,'--out',restored);check(structural(typed('ir',restored))==structural(ir.read_bytes()),'recovery','exact IR8 structure')
            route={};values=[[],[],[],[]]
            for row in rows:
                reports=[vm(binary,path,row,trace=128) for path in (src,ir,mono,restored)]
                check(reports[0]==reports[1],'wire-trace',(row.name,row.args))
                for i,report in enumerate(reports):
                    values[i].append(value(report));check(report['fuel_used']==reports[0]['fuel_used'] and trace_before(report)==trace_before(reports[0]),'fuel-trace',(row.name,row.args,i))
                check(not reports[0]['trace_truncated'],'trace-complete',(row.name,row.args))
            for name,vals in zip(('vm_source','vm_ir','vm_scalar_monomorph','vm_recovered'),values):compare(route,name,vals,rows,mutation)
            if not skip_native:
                sys.path.insert(0,str(Path(__file__).resolve().parents[1]));import trinity_ir8 as tr
                original_fns=tr.BOOL_FNS;tr.BOOL_FNS={'fieldbool','lazyfield'}
                try:
                    for target in ['c','rust','python']+(['go'] if go else []):
                        compare(route,'native_'+target,tr.native_results(binary,ir,subset,target,cc,rustc,go),subset,mutation,True)
                finally:tr.BOOL_FNS=original_fns
            observations[wd.name]=route
        bad=root/'bad-source.dur';dest=root/'bad-output.durir'
        for source in NESTED_BAD:
            bad.write_text(source,encoding='ascii');typed('ir',bad,'--out',dest,reject=True);check(not dest.exists() and bad.read_text()==source,'refusal',source)
        for gen,limits,want in [(record_bound,(32,33),31),(field_bound,(8,9),0)]:
            for i,count in enumerate(limits):
                bad.write_text(gen(count),encoding='ascii')
                if i==0:
                    wire=root/f'bound-{count}.durir';wire.write_bytes(typed('ir',bad));restored=root/f'bound-{count}-restored.dur';typed('recover',wire,'--out',restored)
                    check(structural(typed('ir',restored))==structural(wire.read_bytes()) and all(value(vm(binary,p,Case('main',(),want)))==want for p in (bad,wire,restored)),'boundary','maximum admitted')
                else:typed('ir',bad,'--out',dest,reject=True);check(not dest.exists(),'boundary','above maximum refused')
        # A first error in written order must survive unused-field removal and
        # declaration-order substitution; use distinct trap kinds as witness.
        for src,want in [
            ('struct R{int a;int b;} int main(){R r=R{b:1/0,a:9223372036854775807+1};return 0;}','division_by_zero'),
            ('struct R{int a;int b;} int main(){R r=R{a:9223372036854775807+1,b:1/0};return 0;}','overflow'),
            ('struct R{int a;int b;} int main(){R r=R{b:1<<64,a:1/0};return 0;}','invalid_shift'),
            ('struct R{int a;int b;} int main(){R r=R{a:1/0,b:1<<64};return 0;}','division_by_zero'),
        ]:
            bad.write_text(src,encoding='ascii');check(value(vm(binary,bad,Case('main',(),want)))==want,'order-counterexample',want)
    return {'binary_sha256':sha(binary.read_bytes()),'reference_sha256':sha(reference.read_bytes()),'counts':dict(counts),
            'vectors':len(rows),'reexport_vectors':len(subset),'observations':observations,'proof':False}


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--dur',type=Path,required=True);p.add_argument('--reference',type=Path,required=True)
    p.add_argument('--cc',default='cc');p.add_argument('--rustc',default='rustc');p.add_argument('--go');p.add_argument('--skip-native',action='store_true');p.add_argument('--reference-supports-records',action='store_true');p.add_argument('--report',type=Path)
    args=p.parse_args();result=qualify(args.dur,args.reference,args.cc,args.rustc,args.go,args.skip_native,args.reference_supports_records);text=json.dumps(result,sort_keys=True,indent=2)+'\n'
    if args.report:
        with args.report.open('x') as file:file.write(text)
    print(text,end='')
if __name__=='__main__':main()
