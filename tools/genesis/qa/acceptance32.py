#!/usr/bin/env python3
"""Independent bounded linear scalar mutation differential on scalar-erased IR8."""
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

OPS={'add':'+','sub':'-','mul':'*','div':'/','rem':'%','and':'&','or':'|','xor':'^','shl':'<<','shr':'>>'}
NESTED=''.join(f'int op{name}(int a,int b){{mut int x=a;x {op}= b;return x;}}\n' for name,op in OPS.items())+'''int twice(int x){return x+x;}
int overwrite(int a,int b){mut int x=a;x+=b;x=42;return x;}
int settrap(int a,int b){mut int x=a;x=a/b;x=42;return x;}
int rhscall(int a,int b){mut int x=a;x+=twice(b);return x;}
int rhsfirst(int a,int b){mut int x=a;x+=(a/b);x=42;return x;}
int snapshot(int a,int b){mut int x=a;int old=x;x=b;x^=old;return x;}
int cross(int a,int b){mut int x=a;mut int y=b;x^=y;y=x;y&=a;return y;}
bool boolset(bool a,bool b){mut bool x=a;bool old=x;x=!x;x=b;return old!=x;}
bool boollazy(bool a,int b){mut bool x=a;x=!x;return x&&(1/b>0);}
int chooseversion(int a,int b,bool c){mut int x=a;mut bool ok=c;int old=x;x=b;ok=!ok;if(ok){return x;}else{return old;}}
int main(){mut int x=20;mut bool ok=false;x+=1;x=twice(x);ok=x==42;int latest=x;x=0;if(ok){return latest;}else{return x;}}
'''
MONOMORPH=''.join(f'int op{name}(int a,int b){{int v0=a;int v1=v0 {op} b;return v1;}}\n' for name,op in OPS.items())+'''int twice(int x){return x+x;}
int overwrite(int a,int b){int v0=a;int v1=v0+b;int v2=42;return v2;}
int settrap(int a,int b){int v0=a;int v1=a/b;int v2=42;return v2;}
int rhscall(int a,int b){int v0=a;int v1=v0+twice(b);return v1;}
int rhsfirst(int a,int b){int v0=a;int v1=v0+(a/b);int v2=42;return v2;}
int snapshot(int a,int b){int v0=a;int old=v0;int v1=b;int v2=v1^old;return v2;}
int cross(int a,int b){int v0=a;int v1=b;int v2=v0^v1;int v3=v2;int v4=v3&a;return v4;}
bool boolset(bool a,bool b){bool v0=a;bool old=v0;bool v1=!v0;bool v2=b;return old!=v2;}
bool boollazy(bool a,int b){bool v0=a;bool v1=!v0;return v1&&(1/b>0);}
int chooseversion(int a,int b,bool c){int v0=a;bool k0=c;int old=v0;int v1=b;bool k1=!k0;if(k1){return v1;}else{return old;}}
int main(){int v0=20;bool k0=false;int v1=v0+1;int v2=twice(v1);bool k1=v2==42;int latest=v2;int v3=0;if(k1){return latest;}else{return v3;}}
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


def compound(op,x,y):
    if op=='add':return checked(x+y)
    if op=='sub':return checked(x-y)
    if op=='mul':return checked(x*y)
    if op=='div':return quotient(x,y)
    if op=='rem':return x-quotient(x,y)*y
    if op=='and':return x&y
    if op=='or':return x|y
    if op=='xor':return x^y
    if op=='shl':return shift(x,y)
    if op=='shr':
        if not 0<=y<=63:raise Trap('invalid_shift')
        return x//2**y
    raise ValueError(op)

def oracle(name,args,mutant=False):
    # Independent sequential store model, not candidate lowering.
    try:
        if name.startswith('op'):
            x,y=args
            op=name[2:]
            return compound('sub' if mutant and op=='add' else op,x,y)
        if name=='twice':return checked(args[0]*2)
        if name=='overwrite':x,y=args;compound('add',x,y);return 42
        if name=='settrap':x,y=args;quotient(x,y);return 42
        if name=='rhscall':x,y=args;return checked(x+checked(y*2))
        if name=='rhsfirst':x,y=args;checked(x+quotient(x,y));return 42
        if name=='snapshot':x,y=args;old=x;x=y;x=x^old;return x
        if name=='cross':x,y=args;x=x^y;y=x;y=y&args[0];return y
        if name=='boolset':x,y=args;old=x;x=not x;x=y;return old!=x
        if name=='boollazy':x,b=args;x=not x;return x and quotient(1,b)>0
        if name=='chooseversion':x,y,ok=args;old=x;x=y;ok=not ok;return x if ok else old
        if name=='main':x=20;ok=False;x=x+1;x=x*2;ok=x==42;latest=x;x=0;return latest if ok else x
    except Trap as exc:return str(exc)
    raise ValueError(name)

def cases():
    ed=EDGES
    counts=(-1,0,1,2,7,31,32,62,63,64,MAX)
    sigs={'op'+op:(ed,counts if op in ('shl','shr') else ed) for op in OPS}
    sigs.update({'twice':(ed,),**{name:(ed,ed) for name in ('overwrite','settrap','rhscall','rhsfirst','snapshot','cross')},
                 'boolset':(BOOL,BOOL),'boollazy':(BOOL,ed),'chooseversion':(ed,ed,BOOL),'main':()})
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
    marker='int opadd(int a,int b){int v0=a;int v1=v0 + b;return v1;}' if mono else 'int opadd(int a,int b){mut int x=a;x += b;return x;}'
    replacement='int opadd(int a,int b){int v0=a;int v1=v0 - b;return v1;}' if mono else 'int opadd(int a,int b){mut int x=a;x -= b;return x;}'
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


NESTED_BAD=[
 'int main(){int x=1;x=2;return x;}',
 'int main(){mut int x=1;x=true;return x;}',
 'int main(){mut bool x=false;x=42;return 0;}',
 'int main(){mut bool x=false;x+=true;return 0;}',
 'int main(){mut bool x=false;x&=true;return 0;}',
 'int f(int x){x=42;return x;} int main(){return f(1);}',
 'int f(mut int x){x=42;return x;} int main(){return f(1);}',
 'int main(){mut int x=1;if(true){x=42;return x;}else{return 0;}}',
 'int main(){mut int x=1;if(true){x=2;}else{x=3;}return x;}',
 'int main(){mut int x=0;while(x<3){x+=1;}return x;}',
 'int main(){mut int x=0;loop{x+=1;}return x;}',
 'int main(){mut auto x=1;x=2;return x;}',
 'int main(){mut int x=1;int genesis_mut_2=2;x=42;return x;}',
 'int main(){mut int x=1;x=42;int genesis_mut_1=2;return x;}',
 'int genesis_mut_1(){return 0;} int main(){mut int x=1;x=42;return x;}',
 'int f(int genesis_mut_1){mut int x=1;x=42;return x;} int main(){return f(0);}',
 'int main(){mut int x=1;mut int x=2;return x;}',
 'int main(){mut int x=1;Tuple<int> t=(1,);x=t.0;return x;}',
 'int main(){mut int x=1;int[1] a=[42];x=a[0];return x;}',
 'struct R{int a;} int main(){mut int x=1;R r=R{a:42};x=r.a;return x;}',
 'T id<T>(T a){return a;} int main(){mut int x=1;x=id::<int>(42);return x;}',
 'int main(){mut int x=1;mut ref int p=mut ref x;*p=42;return x;}',
 'int main(){mut int x=1;{mut int y=2;y=42;x=y;}return x;}',
 'int main(){mut int x=1;if(true){return x;}else{x=42;return x;}}',
 'int main(){mut bool x=false;x=true&&false;if(x){return 1;}else{return 42;}}',
 'int main(){mut bool x=false;x=!x||true;if(x){return 1;}else{return 42;}}',
 'int main(){mut int x=1;y=42;return x;}',
 'int main(){mut int x=1;return x+true;}',
]
def qualify(binary,reference,cc='cc',rustc='rustc',go=None,skip_native=False,reference_supports_linear=False,candidate_supports_join=False,reference_supports_join=False,candidate_supports_lexical=False,reference_supports_lexical=False,candidate_supports_loans=False,reference_supports_loans=False):
    binary=binary.resolve(strict=True);reference=reference.resolve(strict=True)
    counts=collections.Counter();observations={};rows=cases();subset=representative(rows)
    def check(ok,category,detail):
        if not ok:raise AssertionError(f'{category}: {detail}')
        counts[category]+=1
    with tempfile.TemporaryDirectory(prefix='dur-ir8-linear-mutation-') as tmp:
        root=Path(tmp)
        def typed(*args,exe=binary,reject=False):return invoke([exe,'typed',*args],root,reject=reject)
        old=root/'previous-shapes.dur'
        import acceptance28 as prev
        import acceptance29 as previous
        import acceptance30 as records
        import acceptance31 as arrays
        for source in (prev.TUPLE,previous.NESTED,previous.MONOMORPH,records.NESTED,arrays.NESTED):
            old.write_text(source,encoding='ascii')
            for args in [('ir',old),('run',old),*[('convert',old,'--to',x) for x in ('c','rust','python','go')]]:
                check(typed(*args)==typed(*args,exe=reference),'old-profile-bytes',args[0])
        old.write_text(NESTED,encoding='ascii')
        if reference_supports_linear:
            for args in [('ir',old),('run',old),*[('convert',old,'--to',x) for x in ('c','rust','python','go')]]:
                check(typed(*args)==typed(*args,exe=reference),'prior-linear-bytes',args[0])
        else:typed('ir',old,exe=reference,reject=True);check(True,'baseline','prior mutation refusal')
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
                original_fns=tr.BOOL_FNS;tr.BOOL_FNS={'boolset','boollazy'}
                try:
                    for target in ['c','rust','python']+(['go'] if go else []):
                        compare(route,'native_'+target,tr.native_results(binary,ir,subset,target,cc,rustc,go),subset,mutation,True)
                finally:tr.BOOL_FNS=original_fns
            observations[wd.name]=route
        bad=root/'bad-source.dur';dest=root/'bad-output.durir'
        for source in NESTED_BAD:
            bad.write_text(source,encoding='ascii')
            if candidate_supports_join and source=='int main(){mut int x=1;if(true){x=2;}else{x=3;}return x;}':
                wire=root/'known-join.durir';wire.write_bytes(typed('ir',bad));restored=root/'known-join-restored.dur';typed('recover',wire,'--out',restored)
                if reference_supports_join:
                    check(typed('ir',bad)==typed('ir',bad,exe=reference),'join-baseline','previous exact wire')
                else:typed('ir',bad,exe=reference,reject=True);check(True,'join-baseline','prior refusal')
                check(all(value(vm(binary,p,Case('main',(),2)))==2 for p in (bad,wire,restored)),'join-admitted','historical join fixture source/IR/recovered')
            elif candidate_supports_lexical and source=='int main(){mut int x=1;{mut int y=2;y=42;x=y;}return x;}':
                wire=root/'known-lexical.durir';wire.write_bytes(typed('ir',bad));restored=root/'known-lexical-restored.dur';typed('recover',wire,'--out',restored)
                if reference_supports_lexical:
                    check(typed('ir',bad)==typed('ir',bad,exe=reference),'lexical-baseline','previous exact wire')
                else:typed('ir',bad,exe=reference,reject=True);check(True,'lexical-baseline','prior refusal')
                check(all(value(vm(binary,p,Case('main',(),42)))==42 for p in (bad,wire,restored)),'lexical-admitted','historical lexical fixture source/IR/recovered')
            elif candidate_supports_loans and source=='int main(){mut int x=1;mut ref int p=mut ref x;*p=42;return x;}':
                wire=root/'known-loan.durir';wire.write_bytes(typed('ir',bad));restored=root/'known-loan-restored.dur';typed('recover',wire,'--out',restored)
                if reference_supports_loans:
                    check(typed('ir',bad)==typed('ir',bad,exe=reference),'loan-baseline','previous exact wire')
                else:typed('ir',bad,exe=reference,reject=True);check(True,'loan-baseline','prior refusal')
                check(all(value(vm(binary,p,Case('main',(),42)))==42 for p in (bad,wire,restored)),'loan-admitted','historical direct loan fixture source/IR/recovered')
                conflict=root/'conflicting-loan.dur';conflict.write_text('int main(){mut int x=1;mut ref int p=mut ref x;x=42;return *p;}')
                typed('ir',conflict,'--out',dest,reject=True);check(not dest.exists(),'loan-conflict-refused','original conflict remains refused')
            else:
                typed('ir',bad,'--out',dest,reject=True);check(not dest.exists() and bad.read_text()==source,'refusal',source)
        for src,want in [
            ('int main(){mut int x=9223372036854775807;x+=1;x=42;return x;}','overflow'),
            ('int main(){mut int x=1;x=1/0;x=42;return x;}','division_by_zero'),
            ('int main(){mut int x=1;x<<=64;x=42;return x;}','invalid_shift'),
            ('int main(){mut int x=-9223372036854775808;x%=-1;x=42;return x;}','overflow'),
            ('int main(){mut int x=1/0;x=42;return x;}','division_by_zero'),
            ('int main(){mut int x=9223372036854775807;x+=(1/0);x=42;return x;}','division_by_zero'),
            ('int main(){mut int x=1<<64;x=1/0;return x;}','invalid_shift'),
        ]:
            bad.write_text(src,encoding='ascii');check(value(vm(binary,bad,Case('main',(),want)))==want,'order-counterexample',want)
        bad.write_text('int f(int x){return x+x;} int main(){mut int x=0;x+=f(21);int old=x;x=2;return old+x;}',encoding='ascii')
        r=vm(binary,bad,Case('main',(),44),trace=128);before=trace_before(r)
        check(value(r)==44 and sum(1 for name,pc,op,fuel in before if name=='f' and pc==0)==1,'rhs-once','one RHS call and snapshot preserved')
        # Mutable declaration with no assignment remains equivalent to an
        # immutable scalar bind; this was a historical blanket refusal.
        bad.write_text('int main(){mut bool x=true;if(x){return 42;}else{return 0;}}',encoding='ascii')
        check(value(vm(binary,bad,Case('main',(),42)))==42,'no-write','mutable declaration without assignment')
    return {'binary_sha256':sha(binary.read_bytes()),'reference_sha256':sha(reference.read_bytes()),'counts':dict(counts),
            'vectors':len(rows),'reexport_vectors':len(subset),'observations':observations,'proof':False}


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--dur',type=Path,required=True);p.add_argument('--reference',type=Path,required=True)
    p.add_argument('--cc',default='cc');p.add_argument('--rustc',default='rustc');p.add_argument('--go');p.add_argument('--skip-native',action='store_true');p.add_argument('--reference-supports-linear',action='store_true');p.add_argument('--candidate-supports-join',action='store_true');p.add_argument('--reference-supports-join',action='store_true');p.add_argument('--candidate-supports-lexical',action='store_true');p.add_argument('--reference-supports-lexical',action='store_true');p.add_argument('--candidate-supports-loans',action='store_true');p.add_argument('--reference-supports-loans',action='store_true');p.add_argument('--report',type=Path)
    args=p.parse_args();result=qualify(args.dur,args.reference,args.cc,args.rustc,args.go,args.skip_native,args.reference_supports_linear,args.candidate_supports_join,args.reference_supports_join,args.candidate_supports_lexical,args.reference_supports_lexical,args.candidate_supports_loans,args.reference_supports_loans);text=json.dumps(result,sort_keys=True,indent=2)+'\n'
    if args.report:
        with args.report.open('x') as file:file.write(text)
    print(text,end='')
if __name__=='__main__':main()
