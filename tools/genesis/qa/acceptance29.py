#!/usr/bin/env python3
"""Independent nested immutable tuple differential and scoped L4 witnesses."""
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

NESTED='''int choose(int a,int b,bool c){if(c){return a;}else{return b;}}
int takefirst(int a,int b,bool c){Tuple<Tuple<int,int>,bool> t=((a,b),c);return t.0.0;}
int callfirst(int a,int b,bool c){Tuple<Tuple<int,int>,bool> t=((a,b),c);return takefirst(t.0.0,t.0.1,t.1);}
int pair(int x,int y){Tuple<Tuple<int,int>,bool> t=((x+1,y),true);return t.0.0+t.0.1;}
int ordered(int x,int y){Tuple<Tuple<int,int>,int> t=((x/y,x<<y),x+1);return 42;}
int unused(int x,int y){Tuple<Tuple<int,int>,bool> t=((x,x/y),false);return t.0.0;}
bool fieldbool(int x,bool b){Tuple<int,Tuple<bool,int>> t=(x,(b,x));return t.1.0;}
bool lazyfield(bool a,int x,int y){Tuple<Tuple<bool,int>,int> t=((a,x),y);return t.0.0&&(t.0.1/t.1>0);}
int selectpair(int a,int b,bool c){Tuple<Tuple<int,bool>,Tuple<int,bool>> t=((a,c),(b,!c));if(t.0.1){return t.0.0;}else{return t.1.0;}}
int depththree(int a,int b,bool c,bool d){Tuple<Tuple<Tuple<int,bool>,int>,bool> t=(((a,c),b),d);if(t.0.0.1&&t.1){return t.0.0.0;}else{return t.0.1;}}
int nestedlocals(int a,int b,bool c){Tuple<Tuple<int,bool>,int> t=((a,c),b);Tuple<int,Tuple<bool,int>> u=(t.0.0^t.1,(!t.0.1,t.1));if(u.1.0){return u.0;}else{return t.0.0;}}
int callprojection(int a,int b,bool c){Tuple<Tuple<int,bool>,int> t=((a,c),b);return choose(t.0.0,t.1,t.0.1);}
int main(){return takefirst(42,17,true);}
'''
MONOMORPH='''int choose(int a,int b,bool c){if(c){return a;}else{return b;}}
int takefirst(int a,int b,bool c){int v0=a;int v1=b;bool v2=c;return v0;}
int callfirst(int a,int b,bool c){int v0=a;int v1=b;bool v2=c;return takefirst(v0,v1,v2);}
int pair(int x,int y){int v0=x+1;int v1=y;bool v2=true;return v0+v1;}
int ordered(int x,int y){int v0=x/y;int v1=x<<y;int v2=x+1;return 42;}
int unused(int x,int y){int v0=x;int v1=x/y;bool v2=false;return v0;}
bool fieldbool(int x,bool b){int v0=x;bool v1=b;int v2=x;return v1;}
bool lazyfield(bool a,int x,int y){bool v0=a;int v1=x;int v2=y;return v0&&(v1/v2>0);}
int selectpair(int a,int b,bool c){int v0=a;bool v1=c;int v2=b;bool v3=!c;if(v1){return v0;}else{return v2;}}
int depththree(int a,int b,bool c,bool d){int v0=a;bool v1=c;int v2=b;bool v3=d;if(v1&&v3){return v0;}else{return v2;}}
int nestedlocals(int a,int b,bool c){int v0=a;bool v1=c;int v2=b;int v3=v0^v2;bool v4=!v1;int v5=v2;if(v4){return v3;}else{return v0;}}
int callprojection(int a,int b,bool c){int v0=a;bool v1=c;int v2=b;return choose(v0,v2,v1);}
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
    marker='int takefirst(int a,int b,bool c){int v0=a;int v1=b;' if mono else 'int takefirst(int a,int b,bool c){Tuple<Tuple<int,int>,bool> t=((a,b),c);'
    replacement='int takefirst(int a,int b,bool c){int v0=b;int v1=a;' if mono else 'int takefirst(int a,int b,bool c){Tuple<Tuple<int,int>,bool> t=((b,a),c);'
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


def leaf_bound(count):
    # Four eight-field children = exactly 32 leaves; optional extra root
    # scalar makes 33 without violating the per-node 1..8 arity bound.
    typ='Tuple<'+','.join(['Tuple<int,int,int,int,int,int,int,int>']*4+(['int'] if count==33 else []))+'>'
    val='('+','.join(['('+','.join(str(i*8+j) for j in range(8))+')' for i in range(4)]+(['99'] if count==33 else []))+')'
    return f'int main(){{{typ} t={val};return t.3.7;}}'

NESTED_BAD=[
 'int main(){Tuple<Tuple<int,bool>,int> t=((1,true),2);return t.0;}',
 'int main(){Tuple<Tuple<int,bool>,int> t=((1,true),2);Tuple<int,bool> u=t.0;return u.0;}',
 'int main(){Tuple<Tuple<int,bool>,int> t=((1,true),2);Tuple<Tuple<int,bool>,int> u=(t.0,3);return u.1;}',
 'int main(){Tuple<Tuple<int,bool>,int> t=((1,true),2);Tuple<Tuple<int,bool>,int> u=t;return u.1;}',
 'int main(){Tuple<Tuple<int,bool>,int> t=((1,true),2);return t.0.2;}',
 'int main(){Tuple<Tuple<int,bool>,int> t=((1,true),2);return t.1.0;}',
 'int main(){Tuple<Tuple<int,bool>,int> t=((true,1),2);return 0;}',
 'int main(){Tuple<Tuple<int,bool>,int> t=((1,),2);return 0;}',
 'int main(){Tuple<Tuple<int,bool>,int> t=((1,true,2),3);return 0;}',
 'int main(){Tuple<Tuple<int,bool>,int> t=(1,2);return 0;}',
 'int main(){mut Tuple<Tuple<int,bool>,int> t=((1,true),2);return t.0.0;}',
 'int main(){Tuple<Tuple<int,bool>,int> t=((1,true),2);t.0.0=3;return t.0.0;}',
 'int main(){return ((1,true),2).0.0;}',
 'int f(Tuple<Tuple<int,bool>,int> t){return t.0.0;} int main(){return 0;}',
 'Tuple<Tuple<int,bool>,int> f(int a){return ((a,true),2);} int main(){return 0;}',
 'int main(){if(true){Tuple<Tuple<int,bool>,int> t=((1,true),2);return t.0.0;}else{return 0;}}',
 'int main(){Tuple<Tuple<int,bool>,int> t=((1,true),2);if(true){return 0;}else{return t.0.2;}}',
 'T id<T>(T a){return a;} int main(){Tuple<Tuple<int,bool>,int> t=((1,true),2);return id::<int>(t.0.0);}',
 'int main(){Tuple<Tuple<Tuple<Tuple<int>,int>,int>,int> t=((((1,),2),3),4);return t.0.0.0.0;}',
 'int main(){Tuple<Tuple<int,int,int,int,int,int,int,int,int>,int> t=((1,2,3,4,5,6,7,8,9),10);return t.0.0;}',
 'int main(){int genesis_tuple_1_0_1=7;Tuple<Tuple<int,bool>,int> t=((1,true),2);return t.1;}',
 'int main(){Tuple<Tuple<int,bool>,int> t=((1,true),2);int genesis_tuple_0_0_1=7;return t.1;}',
]


def l4_qualify(binary,root,check):
    # Use the integration checker when this script runs in the final tree.
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'sentinel'))
    import verify_ir_equivalence as integer_l4
    import verify_typed_boolean_equivalence as bool_l4
    def make(name,text):
        src=root/(name+'.dur');src.write_text(text,encoding='ascii');ir=src.with_suffix('.durir');ir.write_bytes(invoke([binary,'typed','ir',src],root));return src,ir
    lhs,li=make('nested-eager','int f(int x,int y){Tuple<Tuple<int,int>,int> t=((x/y,x<<y),0);return t.0.0;} int main(){return 0;}')
    rhs,ri=make('scalar-eager','int f(int x,int y){int a=x/y;int b=x<<y;int c=0;return a;} int main(){return 0;}')
    drop,di=make('drop-unused-field','int f(int x,int y){return x/y;} int main(){return 0;}')
    swap,si=make('reorder-fields','int f(int x,int y){Tuple<Tuple<int,int>,int> t=((x<<y,x/y),0);return t.0.1;} int main(){return 0;}')
    check(structural(li.read_bytes())==structural(ri.read_bytes()),'l4-scalar-structure','nested eager/scalar eager exact')
    for mode in (False,True):
        for left,leftir,right,rightir in [(lhs,li,rhs,ri),(lhs,li,drop,di),(lhs,li,swap,si)]:
            proof=integer_l4.compare_files(leftir,rightir,'f',binary,left,right,checked_constants=mode)
            check(proof['status']=='UNKNOWN' and proof.get('source_replay_match') is True,'l4-scope','i64 local scope fail-closed')
    for args,other,want in [((1,-1),di,('invalid_shift',-1)),((MIN,-1),si,('overflow','invalid_shift'))]:
        row=Case('f',args,0);got=(value(vm(binary,li,row)),value(vm(binary,other,row)))
        check(got==want,'l4-counterexample',(args,got,want))
    # Nested pure Bool is erased to already-bounded local scalar IR. Existing
    # Bool local truth-table proof may verify this leaf, not tuple ownership.
    _,a_ir=make('nested-bool','bool proof(bool a,bool b,bool c){Tuple<Tuple<bool,bool>,bool> t=((a,b),c);return (t.0.0&&t.0.1)||t.1;} int main(){return 0;}')
    _,b_ir=make('plain-bool','bool proof(bool a,bool b,bool c){return (a&&b)||c;} int main(){return 0;}')
    _,m_ir=make('mutant-bool','bool proof(bool a,bool b,bool c){Tuple<Tuple<bool,bool>,bool> t=((a,b),c);return (t.0.0||t.0.1)||t.1;} int main(){return 0;}')
    proof=bool_l4.compare_files(a_ir,b_ir,'proof');check(proof['status']=='VERIFIED' and proof.get('checked_inputs')==8,'l4-bool','complete bounded Bool truth domain')
    failure=bool_l4.compare_files(a_ir,m_ir,'proof');check(failure['status']=='FAILED' and failure.get('counterexample'),'l4-bool','mutant proof counterexample')
    for args in itertools.product(BOOL,repeat=3):
        a,b,c=args;row=Case('proof',args,False)
        for path,want in [(a_ir,(a and b) or c),(b_ir,(a and b) or c),(m_ir,(a or b) or c)]:
            check(value(vm(binary,path,row)) is want,'l4-bool-vm',(args,path.name,want))


def qualify(binary,reference,cc='cc',rustc='rustc',go=None,skip_native=False,skip_l4=False,reference_supports_nested=False):
    binary=binary.resolve(strict=True);reference=reference.resolve(strict=True)
    counts=collections.Counter();observations={};rows=cases();subset=representative(rows)
    def check(ok,category,detail):
        if not ok:raise AssertionError(f'{category}: {detail}')
        counts[category]+=1
    with tempfile.TemporaryDirectory(prefix='dur-ir8-nested-tuple-') as tmp:
        root=Path(tmp)
        def typed(*args,exe=binary,reject=False):return invoke([exe,'typed',*args],root,reject=reject)
        old=root/'previous-flat.dur'
        import acceptance28 as prev
        old.write_text(prev.TUPLE,encoding='ascii')
        for args in [('ir',old),('run',old),*[('convert',old,'--to',x) for x in ('c','rust','python','go')]]:
            check(typed(*args)==typed(*args,exe=reference),'old-flat-bytes',args[0])
        old.write_text(NESTED,encoding='ascii')
        if reference_supports_nested:
            for args in [('ir',old),('run',old),*[('convert',old,'--to',x) for x in ('c','rust','python','go')]]:
                check(typed(*args)==typed(*args,exe=reference),'prior-nested-bytes',args[0])
        else:typed('ir',old,exe=reference,reject=True);check(True,'baseline','prior nested tuple refusal')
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
        for count in (32,33):
            bad.write_text(leaf_bound(count),encoding='ascii')
            if count==32:
                wire=root/'bound32.durir';wire.write_bytes(typed('ir',bad));restored=root/'bound32-restored.dur';typed('recover',wire,'--out',restored)
                check(structural(typed('ir',restored))==structural(wire.read_bytes()) and all(value(vm(binary,p,Case('main',(),31)))==31 for p in (bad,wire,restored)),'leaf-bound','32 exact leaves admitted')
            else:typed('ir',bad,'--out',dest,reject=True);check(not dest.exists(),'leaf-bound','33 leaves refused')
        # Prior flat source singleton and new nested singleton both valid;
        # nested singleton proves the lower limit is recursive, not guessed.
        for source,want in [('int main(){Tuple<int> t=(42,);return t.0;}',42),('int main(){Tuple<Tuple<int>,bool> t=((42,),true);return t.0.0;}',42)]:
            bad.write_text(source,encoding='ascii');check(value(vm(binary,bad,Case('main',(),want)))==want,'singleton','recursive singleton admitted')
        if not skip_l4:
            l4root=root/'l4';l4root.mkdir();l4_qualify(binary,l4root,check)
    return {'binary_sha256':sha(binary.read_bytes()),'reference_sha256':sha(reference.read_bytes()),'counts':dict(counts),
            'vectors':len(rows),'reexport_vectors':len(subset),'observations':observations,'proof':False}


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--dur',type=Path,required=True);p.add_argument('--reference',type=Path,required=True)
    p.add_argument('--cc',default='cc');p.add_argument('--rustc',default='rustc');p.add_argument('--go');p.add_argument('--skip-native',action='store_true');p.add_argument('--skip-l4',action='store_true');p.add_argument('--reference-supports-nested',action='store_true');p.add_argument('--report',type=Path)
    args=p.parse_args();result=qualify(args.dur,args.reference,args.cc,args.rustc,args.go,args.skip_native,args.skip_l4,args.reference_supports_nested);text=json.dumps(result,sort_keys=True,indent=2)+'\n'
    if args.report:
        with args.report.open('x') as file:file.write(text)
    print(text,end='')
if __name__=='__main__':main()
