#!/usr/bin/env python3
"""Independent terminal Bool lazy-return qualification, finite tests not proof."""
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
EDGES = (MIN, -2, -1, 0, 1, 2, 63, 64, MAX)


class Trap(Exception): pass


def checked(n):
    if n < MIN or n > MAX: raise Trap('overflow')
    return n


def quotient(a,b):
    if b == 0: raise Trap('division_by_zero')
    if a == MIN and b == -1: raise Trap('overflow')
    result=abs(a)//abs(b)
    return -result if (a<0)!=(b<0) else result


def remainder(a,b): return a-quotient(a,b)*b


def shift(a,b):
    if not 0<=b<=63: raise Trap('invalid_shift')
    return checked(a*2**b)


def A(i): return ('arg',i)
def N(x): return ('not',x)
def AND(a,b): return ('and',a,b)
def OR(a,b): return ('or',a,b)
def CALL(name,*args): return ('call',name,*args)
def C(i): return ('const',i)
def B(v): return ('bool',v)
def OP(op,a,b): return (op,a,b)
def IF(c,a,b): return ('if',c,a,b)

# Trusted source and independently authored AST oracle. AST is not parsed from
# emitted source or wire, and arithmetic does not use a target shift/div convention.
SOURCE='''bool flip(bool a){return !a;}
bool both(bool a,bool b){return a&&b;}
bool either(bool a,bool b){return a||b;}
bool combo(bool a,bool b,bool c,bool d){return !(a&&b)||(c&&!d);}
bool xorish(bool a,bool b){return (!a&&b)||(a&&!b);}
bool choosebool(bool a,bool b,bool c){if(a){return b||c;}else{return !(b&&c);}}
bool guarddiv(bool a,int x,int y){return a&&(x/y>0);}
bool guardrem(bool a,int x,int y){return a||(x%y==0);}
bool guardshift(bool a,int x,int y){return a&&((x<<y)==1);}
bool leftfirst(bool a,int x,int y){return (x/y>0)&&a;}
bool firsttrap(bool a,int x,int y){return a||(((x/y)==(x<<y))&&!a);}
bool callee(int x,int y){return x/y>0;}
bool callgate(bool a,int x,int y){return a&&callee(x,y);}
bool cascade(bool a,bool b,bool c){return both(a,b)||c;}
int choose(int x,int y,bool b){if(b){return x;}else{return y;}}
int main(){return 0;}
'''


def oracle_functions(mutant=False):
    return {
        'flip': N(A(0)),
        'both': OR(A(0),A(1)) if mutant else AND(A(0),A(1)),
        'either': OR(A(0),A(1)),
        'combo': OR(N(AND(A(0),A(1))),AND(A(2),N(A(3)))),
        'xorish': OR(AND(N(A(0)),A(1)),AND(A(0),N(A(1)))),
        'choosebool': IF(A(0),OR(A(1),A(2)),N(AND(A(1),A(2)))),
        'guarddiv': AND(A(0),OP('gt',OP('div',A(1),A(2)),C(0))),
        'guardrem': OR(A(0),OP('eq',OP('rem',A(1),A(2)),C(0))),
        'guardshift': AND(A(0),OP('eq',OP('shl',A(1),A(2)),C(1))),
        'leftfirst': AND(OP('gt',OP('div',A(1),A(2)),C(0)),A(0)),
        'firsttrap': OR(A(0),AND(OP('eq',OP('div',A(1),A(2)),OP('shl',A(1),A(2))),N(A(0)))),
        'callee': OP('gt',OP('div',A(0),A(1)),C(0)),
        'callgate': AND(A(0),CALL('callee',A(1),A(2))),
        'cascade': OR(CALL('both',A(0),A(1)),A(2)),
        'choose': IF(A(2),A(0),A(1)),
        'main': C(0),
    }


def lazy(e): return e[0] in ('and','or') or e[0]=='not' and lazy(e[1])


def oracle(name,args,mutant=False):
    funcs=oracle_functions(mutant); events=[]; trap_fn=None
    def mark(fn,op): events.append((fn,op))
    def scalar(e,fn,values):
        nonlocal trap_fn
        op,*children=e
        if op=='arg':mark(fn,f'Arg({children[0]})');return values[children[0]]
        if op=='const':mark(fn,f'Const({children[0]})');return children[0]
        if op=='bool':mark(fn,f'Bool({str(children[0]).lower()})');return children[0]
        if op=='not':
            v=scalar(children[0],fn,values);mark(fn,'Not');return not v
        if op=='call':
            callee,*es=children;a=tuple(scalar(x,fn,values) for x in es)
            mark(fn,'Call');return terminal(funcs[callee],callee,a)
        a=scalar(children[0],fn,values);b=scalar(children[1],fn,values)
        mark(fn,{'gt':'Gt','eq':'Eq','div':'Div','rem':'Rem','shl':'Shl'}[op])
        try: return {'gt':lambda:a>b,'eq':lambda:a==b,'div':lambda:quotient(a,b),
                   'rem':lambda:remainder(a,b),'shl':lambda:shift(a,b)}[op]()
        except Trap:
            trap_fn=fn;raise
    def predicate(e,fn,values):
        op,*children=e
        if op=='and':return predicate(children[0],fn,values) and predicate(children[1],fn,values)
        if op=='or':return predicate(children[0],fn,values) or predicate(children[1],fn,values)
        if op=='not' and lazy(children[0]):return not predicate(children[0],fn,values)
        v=scalar(e,fn,values);mark(fn,'BranchFalse');return v
    def terminal(e,fn,values):
        if e[0]=='if':
            return terminal(e[2] if predicate(e[1],fn,values) else e[3],fn,values)
        if lazy(e):
            v=predicate(e,fn,values);mark(fn,f'Bool({str(v).lower()})')
        else:v=scalar(e,fn,values)
        mark(fn,'Ret');return v
    try:out=terminal(funcs[name],name,args)
    except Trap as exc:out=str(exc)
    return out,events,trap_fn


@dataclass(frozen=True)
class Case:
    name:str
    args:tuple
    result:int|bool|str


def cases():
    sigs={'flip':(BOOL,), 'both':(BOOL,BOOL),'either':(BOOL,BOOL),
          'combo':(BOOL,)*4,'xorish':(BOOL,)*2,'choosebool':(BOOL,)*3,
          'guarddiv':(BOOL,EDGES,EDGES),'guardrem':(BOOL,EDGES,EDGES),
          'guardshift':(BOOL,EDGES,EDGES),'leftfirst':(BOOL,EDGES,EDGES),
          'firsttrap':(BOOL,EDGES,EDGES),'callee':(EDGES,EDGES),'callgate':(BOOL,EDGES,EDGES),
          'cascade':(BOOL,)*3,'choose':((MIN,0,MAX),(MIN,0,MAX),BOOL),'main':()}
    return [Case(n,a,oracle(n,a)[0]) for n,domains in sigs.items() for a in itertools.product(*domains)]


def same(a,b):return type(a) is type(b) and a==b

def sha(data):return hashlib.sha256(data).hexdigest()

def structural(raw):return [b' '.join(x.split()[:2]+x.split()[4:]) if x.startswith(b'fn ') else x for x in raw.splitlines()]

def invoke(argv,cwd,*,reject=False):
    p=subprocess.run([str(x) for x in argv],cwd=cwd,capture_output=True,timeout=60)
    if reject:
        if p.returncode==0 or p.stdout or not p.stderr:raise AssertionError(f'not clean refusal: {argv} {p.returncode} {p.stdout[:200]!r} {p.stderr[:500]!r}')
        return p.stderr
    if p.returncode or p.stderr:raise AssertionError(f'{argv}: {p.returncode} {p.stdout[:200]!r} {p.stderr[:1000]!r}')
    return p.stdout


def vm(binary,path,row,*,trace=128,fuel=None):
    args=[binary,'typed','run',path,'--function',row.name,'--trace',str(trace)]
    for arg in row.args:args.extend(['--arg',str(arg).lower()])
    if fuel is not None:args.extend(['--fuel',str(fuel)])
    return json.loads(invoke(args,path.parent))


def value(report):
    if report.get('profile')!='genesis-typed-vm-v1':raise ValueError('wrong typed VM profile')
    if report.get('outcome')=='trapped':return report['trap']['kind']
    if report.get('outcome')!='returned':raise ValueError('invalid VM outcome')
    cell=report['value']
    if set(cell)=={'bool'} and type(cell['bool']) is bool:return cell['bool']
    if set(cell)=={'int'} and type(cell['int']) is str:
        n=int(cell['int'])
        if MIN<=n<=MAX and str(n)==cell['int']:return n
    raise ValueError(f'bad typed value {cell!r}')


def trace_before(report):
    result=[]
    for e in report['trace']:
        if e['phase']=='before':
            op=e['op']
            if op.startswith('BranchFalse('):op='BranchFalse'
            if op.startswith('Call('):op='Call'
            result.append((e['function'],op))
    return result

FOREIGN_C='''#include <stdbool.h>
bool flip(bool a){return !a;}
bool both(bool a,bool b){return a&&b;}
bool either(bool a,bool b){return a||b;}
bool combo(bool a,bool b,bool c,bool d){return !(a&&b)||(c&&!d);}
bool xorish(bool a,bool b){return (!a&&b)||(a&&!b);}
bool choosebool(bool a,bool b,bool c){if(a){return b||c;}else{return !(b&&c);}}
bool cascade(bool a,bool b,bool c){return both(a,b)||c;}
int main(void){return 0;}
'''
FOREIGN_RUST='''fn flip(a:bool)->bool{!a}
fn both(a:bool,b:bool)->bool{a&&b}
fn either(a:bool,b:bool)->bool{return a||b;}
fn combo(a:bool,b:bool,c:bool,d:bool)->bool{!(a&&b)||(c&&!d)}
fn xorish(a:bool,b:bool)->bool{(!a&&b)||(a&&!b)}
fn choosebool(a:bool,b:bool,c:bool)->bool{if a {b||c}else{return !(b&&c);}}
fn cascade(a:bool,b:bool,c:bool)->bool{both(a,b)||c}
fn main()->i64{0i64}
'''
FOREIGN_NAMES={'flip','both','either','combo','xorish','choosebool','cascade','main'}

DUR_BAD=[
 'bool f(bool a,bool b){bool x=a&&b;return x;} int main(){return 0;}',
 'bool id(bool x){return x;} bool f(bool a,bool b){return id(a||b);} int main(){return 0;}',
 'bool f(bool a,bool b){return (a&&b)==true;} int main(){return 0;}',
 'bool f(bool a,bool b){return true!=(a||b);} int main(){return 0;}',
 'bool f(bool a,bool b){return false && ((a||b)==true);} int main(){return 0;}',
 'bool f(bool a){return a&&1;} int main(){return 0;}',
 'bool f(bool a){return false&&missing();} int main(){return 0;}',
 'bool f(bool a){return false&&f(a);} int main(){return 0;}',
 'int main(){return true&&false;}',
 'bool main(){return true&&false;}',
]
FOREIGN_BAD={
 'c':[
  'bool f(bool a,bool b){const bool x=a&&b;return x;}','bool id(bool a){return a;} bool f(bool a,bool b){return id(a||b);}',
  'bool f(bool a,bool b){return (a&&b)==true;}','bool f(bool a,bool b){return true!=(a||b);}',
  'bool f(bool a){return a&&1;}','bool f(bool a){return false&&missing();}',
  'bool f(bool a){return false&&f(a);}',
 ],
 'rust':[
  'fn f(a:bool,b:bool)->bool{let x:bool=a&&b;x}', 'fn id(a:bool)->bool{a} fn f(a:bool,b:bool)->bool{id(a||b)}',
  'fn f(a:bool,b:bool)->bool{(a&&b)==true}', 'fn f(a:bool,b:bool)->bool{true!=(a||b)}',
  'fn f(a:bool)->bool{a&&1i64}', 'fn f(a:bool)->bool{false&&missing()}',
  'fn f(a:bool)->bool{false&&f(a)}',
 ],
}


def qualify(binary,reference,cc='cc',rustc='rustc',go=None,llvm_bin=None,skip_native=False):
    binary=binary.resolve(strict=True);reference=reference.resolve(strict=True)
    counts=collections.Counter();observations={};rows=cases()
    def check(ok,category,detail):
        if not ok:raise AssertionError(f'{category}: {detail}')
        counts[category]+=1
    with tempfile.TemporaryDirectory(prefix='dur-ir8-lazy-return-') as tmp:
        root=Path(tmp)
        def run(*args,exe=binary,reject=False):return invoke([exe,*args],root,reject=reject)
        def typed(*args,exe=binary,reject=False):return run('typed',*args,exe=exe,reject=reject)
        baseline=root/'baseline.dur';baseline.write_text('bool f(bool a,bool b){return a&&b;} int main(){return 0;}',encoding='ascii')
        oldcaps=json.loads(typed('capabilities',exe=reference))
        if 'Bool returns only' in oldcaps.get('source',''):
            check(typed('ir',baseline)==typed('ir',baseline,exe=reference),'baseline','previous lazy return wire unchanged')
        else:
            typed('ir',baseline,exe=reference,reject=True);check(True,'baseline','new feature refused before')
        # Preserve actual old wire on IR1--7 and typed IR8 that already admitted
        # scalar Bool returns and terminal lazy conditions. Compare exact CLI bytes.
        old_programs=[
            'int main(){return 42;}', 'int main(){int a=42;return a;}',
            'int main(){if(1==1){return 42;}else{return 0;}}',
            'int main(){if(1==1){if(2==2){return 42;}else{return 0;}}else{return 0;}}',
            'int main(){return 84/2;}', 'int main(){return ~42;}', 'int main(){return -3>>1;}',
        ]
        for i,s in enumerate(old_programs,1):
            baseline.write_text(s)
            check(run('ir',baseline)==run('ir',baseline,exe=reference),'legacy-wire',i)
            check(run('run',baseline)==run('run',baseline,exe=reference),'legacy-vm',i)
            for lang in ('c','rust','python','go'):
                check(run('convert',baseline,'--to',lang)==run('convert',baseline,'--to',lang,exe=reference),'legacy-export',(i,lang))
        for s in ['bool f(bool a){return !a;} int main(){return 0;}',
                  'bool f(bool a,bool b){if(a&&b){return true;}else{return false;}} int main(){return 0;}',
                  'bool f(bool a,bool b){if(!(a||b)){return !a;}else{return b;}} int main(){return 0;}',
                  'bool f(bool a){bool x=!a;if(x){return true;}else{return false;}} int main(){return 0;}']:
            baseline.write_text(s)
            check(typed('ir',baseline)==typed('ir',baseline,exe=reference),'old-typed-wire',s)
            for lang in ('c','rust','python','go'):
                check(typed('convert',baseline,'--to',lang)==typed('convert',baseline,'--to',lang,exe=reference),'old-typed-export',lang)
        for mutant in (False,True):
            wd=root/('mutant' if mutant else 'positive');wd.mkdir()
            src=wd/'fixture.dur';src.write_text(SOURCE.replace('return a&&b;','return a||b;',1) if mutant else SOURCE,encoding='ascii')
            ir=wd/'fixture.durir';ir.write_bytes(typed('ir',src))
            check(ir.read_bytes().startswith(b'DURIR 8 i64-bool-checked\n') and typed('ir',ir)==ir.read_bytes(),'canonical','typed wire exact')
            recovered=wd/'recovered.dur';typed('recover',ir,'--out',recovered)
            check(structural(typed('ir',recovered))==structural(ir.read_bytes()),'recovery','exact IR8 structure')
            original=[r.result for r in rows];expect=[oracle(r.name,r.args,mutant)[0] for r in rows]
            intended={i for i,(a,b) in enumerate(zip(original,expect)) if not same(a,b)}
            route={}
            def compare(name,values,collapsed=False):
                def collapse(v):return 'arithmetic_trap' if collapsed and type(v) is str else v
                ref=[collapse(v) for v in original];want=[collapse(v) for v in expect]
                desired={i for i,(a,b) in enumerate(zip(ref,want)) if not same(a,b)}
                diff={i for i,(a,b) in enumerate(zip(ref,values)) if not same(a,b)}
                wrong={i for i,(a,b) in enumerate(zip(want,values)) if not same(a,b)}
                check(len(values)==len(rows) and diff==desired and not wrong,'equivalence',(name,sorted(wrong)[:10],sorted(diff^desired)[:10]))
                route[name]={'tested':len(values),'mismatches':len(diff),'expected_mismatches':len(desired),'unexpected':[]}
            reports=[]
            for i,row in enumerate(rows):
                expected,events,trapfn=oracle(row.name,row.args,mutant)
                report=vm(binary,src,row);wreport=vm(binary,ir,row)
                check(report==wreport,'wire-trace',(row.name,row.args))
                check(same(value(report),expected),'vm-value',(row.name,row.args,expected,value(report)))
                check(report['fuel_used']==len(events) and trace_before(report)==events and not report['trace_truncated'],
                      'fuel-trace',(row.name,row.args,events,trace_before(report),report['fuel_used']))
                if type(expected) is str:
                    check(report['trap']['function']==trapfn and report['trace'][-1]['phase']=='before','first-trap',(row.name,row.args))
                else:
                    check(report['trace'][-1]['phase']=='after' and report['trace'][-1]['op']=='Ret','terminal-ret',(row.name,row.args))
                short=vm(binary,ir,row,trace=0,fuel=len(events)-1)
                check(value(short)=='fuel_exhausted' and short['fuel_used']==len(events)-1,'fuel-bound',(row.name,row.args))
                restored=vm(binary,recovered,row,trace=0)
                check(same(value(restored),expected) and restored['fuel_used']==len(events),'recovery-vm',(row.name,row.args))
                reports.append((value(report),value(wreport),value(restored)))
            for i,name in enumerate(('vm_source','vm_ir','vm_recovered')):compare(name,[r[i] for r in reports])
            if not skip_native:
                # Reuse the previously qualified transport/compilation adapters;
                # oracle, trace and input corpus in this file are independent.
                sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
                import trinity_ir8 as tr
                original_fns=tr.BOOL_FNS;tr.BOOL_FNS={r.name for r in rows if r.name not in ('main','choose')}
                try:
                    for target in ['c','rust','python']+(['go'] if go else []):
                        compare('native_'+target,tr.native_results(binary,ir,rows,target,cc,rustc,go),True)
                    if llvm_bin:
                        compare('llvm_host',tr.llvm_results(binary,ir,rows,cc,llvm_bin),True)
                finally:tr.BOOL_FNS=original_fns
            observations[wd.name]=route
        # Foreign source-only lane: use all Boolean vectors from the main corpus
        # but execute actual handwritten C and Rust source (entry rename only).
        import acceptance22 as foreignqa
        frows=[r for r in rows if r.name in FOREIGN_NAMES]
        for lang,text in [('c',FOREIGN_C),('rust',FOREIGN_RUST)]:
            for mutant in (False,True):
                wd=root/(lang+('-mutant' if mutant else '-positive'));wd.mkdir()
                foreign=wd/('original.c' if lang=='c' else 'original.rs')
                source=text.replace('return a&&b;','return a||b;',1) if mutant and lang=='c' else text.replace('{a&&b}','{a||b}',1) if mutant else text
                foreign.write_text(source,encoding='ascii')
                imported=wd/'imported.dur';typed('import-source',foreign,'--from',lang,'--out',imported)
                check(typed('import-source',foreign,'--from',lang)==imported.read_bytes(),'foreign-import','stdout and file')
                ir=wd/'imported.durir';ir.write_bytes(typed('ir',imported))
                recovered=wd/'restored.dur';typed('recover',ir,'--out',recovered)
                check(structural(typed('ir',recovered))==structural(ir.read_bytes()),'foreign-recovery','canonical structure')
                expected=[oracle(r.name,r.args,mutant)[0] for r in frows];original=[r.result for r in frows]
                nrows=[(r.name,r.args,r.result) for r in frows]
                actual={'native_original':foreignqa.native_observations(wd,source,'rust' if lang=='rust' else 'c-bool',nrows,cc,rustc),
                        'vm_source':[value(vm(binary,imported,r,trace=0)) for r in frows],
                        'vm_ir':[value(vm(binary,ir,r,trace=0)) for r in frows],
                        'vm_recovered':[value(vm(binary,recovered,r,trace=0)) for r in frows]}
                route={}
                for name,values in actual.items():
                    intended={i for i,(a,b) in enumerate(zip(original,expected)) if not same(a,b)}
                    diff={i for i,(a,b) in enumerate(zip(original,values)) if not same(a,b)}
                    wrong={i for i,(a,b) in enumerate(zip(expected,values)) if not same(a,b)}
                    check(len(values)==len(frows) and diff==intended and not wrong,'foreign-equivalence',(lang,mutant,name,wrong))
                    route[name]={'tested':len(values),'mismatches':len(diff),'expected_mismatches':len(intended),'unexpected':[]}
                observations[wd.name]=route
        bad=root/'bad.dur';output=root/'bad.out'
        for s in DUR_BAD:
            bad.write_text(s);typed('ir',bad,'--out',output,reject=True);check(not output.exists(),'dur-refusal',s)
        for count in (16,17):
            bad.write_text('bool f(bool a){return '+'&&'.join(['a']*count)+';} int main(){return 0;}')
            if count==16:
                check(typed('ir',bad).startswith(b'DURIR 8'),'branch-bound','16 admitted')
            else:
                typed('ir',bad,reject=True);check(True,'branch-bound','17 refused')
        for lang,snippets in FOREIGN_BAD.items():
            for body in snippets:
                bad=root/('bad.c' if lang=='c' else 'bad.rs')
                s=('#include <stdbool.h>\n'+body+'\nint main(void){return 0;}') if lang=='c' else body+'\nfn main()->i64{0i64}'
                bad.write_text(s);typed('import-source',bad,'--from',lang,'--out',output,reject=True);check(not output.exists(),'foreign-refusal',(lang,s))
    return {'binary_sha256':sha(binary.read_bytes()),'reference_sha256':sha(reference.read_bytes()),
            'counts':dict(counts),'observations':observations,'vectors':len(rows),'proof':False}


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--dur',type=Path,required=True);p.add_argument('--reference',type=Path,required=True)
    p.add_argument('--cc',default='cc');p.add_argument('--rustc',default='rustc');p.add_argument('--go');p.add_argument('--llvm-bin',type=Path)
    p.add_argument('--skip-native',action='store_true');p.add_argument('--report',type=Path)
    args=p.parse_args();result=qualify(args.dur,args.reference,args.cc,args.rustc,args.go,args.llvm_bin.resolve(strict=True) if args.llvm_bin else None,args.skip_native)
    output=json.dumps(result,sort_keys=True,indent=2)+'\n'
    if args.report:
        with args.report.open('x') as file:file.write(output)
    print(output,end='')


if __name__=='__main__':main()
