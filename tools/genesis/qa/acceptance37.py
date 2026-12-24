#!/usr/bin/env python3
"""Independent finite immutable payload enum constructor evaluation tests."""
import argparse,itertools,json,sys,tempfile
from pathlib import Path
import acceptance32 as a
import acceptance36
from acceptance34 import checked_invoke
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import trinity_ir8 as tr
CASE=a.Case
EDGES=(a.MIN,a.MIN+1,-9,-1,0,1,7,41,a.MAX-1,a.MAX)
DIVISORS=(-2,-1,0,1,3)
def oracle(name, args, mut=False):
    x,y,b=args
    seen=['first']
    try:
        v=a.checked(x+1)
        seen.append('second');w=a.quotient(10,y)
        seen.append('fourth');z=a.checked(-x)
        if name=='wild':return 42,seen
        if name=='partial':return v,seen
        seen.append('chosen')
        return (v|w if mut else v^w)^z,seen
    except a.Trap as e:return str(e),seen
def source(order,swap,mut):
    head='enum E{'+','.join(order)+'} int first(int n){return n+1;} int second(int n){return 10/n;} int fourth(int n){return -n;} int chosen(int n){return n;}'
    decl='E e=E::V(first(a),second(b),flag,fourth(a));'
    selected='E::V(x,y,p,z)=>{return chosen((x'+('|' if mut else '^')+'y)^z);}'
    partial='E::V(x,_,_,_)=>{return x;}'
    dead='E::N=>{return 1/0;}'
    other='E::Flag(v)=>{return 1<<64;}'
    def match(arm):
        parts=[arm,dead,other]
        if swap:parts=[other,dead,arm]
        return 'match(e){'+','.join(parts)+'}'
    return head+'int full(int a,int b,bool flag){'+decl+match(selected)+'}int partial(int a,int b,bool flag){'+decl+match(partial)+'}int wild(int a,int b,bool flag){'+decl+'match(e){'+dead+',_=>{return 42;}}}int main(){return full(0,1,true);}'
BAD=[
 'enum E{V(int,int,int,int,int),N} int main(){E e=E::V(1,2,3,4,5);match(e){_=>{return 42;}}}',
 'enum E{V(int),A,B,C,D,F,G,H,I} int main(){E e=E::V(1);match(e){_=>{return 42;}}}',
 'enum E{V(int),N} int main(){E e=E::V(42);match(e){E::V(x)=>{return x;}}}',
 'enum E{V(int),N} int main(){E e=E::V(42);match(e){E::V(x)=>{return x;},_=>{return false;}}}',
 'enum E{V(int),N} int main(){E e=E::V(42);match(e){E::V(x)=>{return x;},E::V(y)=>{return y;},_=>{return 0;}}}',
 'enum E{V(int),N} int main(){E e=E::V(42);match(e){_=>{return 42;},E::N=>{return 0;}}}',
 'enum E{V(int),N} int main(){E e=E::V(42);match(e){E::V(x)=>{int z=x;return z;},_=>{return 0;}}}',
 'enum E{V(int),N} int main(){mut E e=E::V(42);match(e){_=>{return 42;}}}',
 'enum E{V(int),N} int main(){E e=E::V(42);E f=E::N;match(e){_=>{return 42;}}}',
 'enum E{V(int),N} int main(){int x=42;E e=E::V(x);match(e){_=>{return 42;}}}',
 'enum E{V(int),N} int f(E e){match(e){_=>{return 42;}}}int main(){return f(E::N);}',
 'enum E{V(int),N} E f(){return E::V(42);}int main(){return 0;}',
 'enum E{V(int),N} int f(int n){E e=E::V(n);match(e){E::V(n)=>{return n;},_=>{return 0;}}}int main(){return f(42);}',
 'enum E{V(int),N} int f(int n){E e=E::V(n);match(e){E::V(e)=>{return e;},_=>{return 0;}}}int main(){return f(42);}',
 'enum E{V(int),N} int helper(){return 0;} int main(){E e=E::V(42);match(e){E::V(x)=>{return x;},_=>{return helper();}}}',
 'enum E{V(int),N} int helper(){return 0;} int main(){E e=E::V(42);match(e){E::V(x)=>{return x;},E::N=>{return helper();}}}',
 'enum E{V(int),N} int f(int n){E e=E::V(n);match(e){E::V(x)=>{return x;},_=>{return f(n);}}}int main(){return f(42);}',
 'enum E{V(int),N} int f(int n){E e=E::V(n);match(e){E::V(x)=>{return f(x);},_=>{return 0;}}}int main(){return f(42);}',
 'enum E{V(int),N} int f(int n){E e=E::V(f(n));match(e){_=>{return 42;}}}int main(){return f(42);}',
]
def qualify(binary,reference,cc,rustc,go,reference_supports_payload=False):
    binary=binary.resolve(strict=True);reference=reference.resolve(strict=True)
    stats={};counts={}
    def count(k):counts[k]=counts.get(k,0)+1
    def compare(key,values,original,expected):
        assert len(values)==len(expected)==len(original)
        assert all(a.same(x,y) for x,y in zip(values,expected)),(key,[(x,y) for x,y in zip(values,expected) if not a.same(x,y)][:10])
        entry=stats.setdefault(key,{'tested':0,'mismatches':0,'expected_mismatches':0,'unexpected':[]})
        entry['tested']+=len(values);entry['mismatches']+=sum(not a.same(x,y) for x,y in zip(values,original));entry['expected_mismatches']+=sum(not a.same(x,y) for x,y in zip(expected,original))
        assert entry['mismatches']==entry['expected_mismatches']
    with tempfile.TemporaryDirectory(prefix='dur-phase40-payload-qa-') as td:
        root=Path(td)
        def typed(*args,exe=binary,reject=False):return checked_invoke([exe,'typed',*args],root,reject=reject)
        old=root/'previous.dur'
        for layout in itertools.permutations(acceptance36.NAMES):
            old.write_text(acceptance36.program(layout,layout,True))
            for args in [('ir',old),('run',old),*[('convert',old,'--to',t) for t in ('c','rust','go','python')]]:
                assert typed(*args)==typed(*args,exe=reference);count('exact-prior')
        rows=[CASE(name,(x,y,b),oracle(name,(x,y,b))[0]) for name,x,y,b in itertools.product(('full','partial','wild'),EDGES,DIVISORS,(False,True))]
        for i,layout in enumerate(itertools.permutations(('V(int,int,bool,int)','N','Flag(bool)'))):
            for mut in (False,True):
                folder=root/f'module-{i}-{mut}';folder.mkdir()
                s=folder/'source.dur';s.write_text(source(layout,i%2,mut))
                if reference_supports_payload:assert typed('ir',s)==typed('ir',s,exe=reference);count('prior-payload-wire')
                else:typed('ir',s,exe=reference,reject=True);count('prior-payload-refusal')
                ir=folder/'source.durir';ir.write_bytes(typed('ir',s));assert typed('ir',ir)==ir.read_bytes()
                out=folder/'recovered.dur';typed('recover',ir,'--out',out);assert a.structural(typed('ir',out))==a.structural(ir.read_bytes());count('recovery')
                original=[r.result for r in rows];expected=[oracle(r.name,r.args,mut)[0] for r in rows];traces=None
                # Every module varies constructor order; a strict cross-product sample
                # still covers boundary traps and both Boolean inputs on later modules.
                selected=rows if i==0 else [r for r in rows if r.args[0] in (a.MIN,0,a.MAX) and r.args[1] in (0,1)]
                original=[r.result for r in selected];expected=[oracle(r.name,r.args,mut)[0] for r in selected]
                for label,path in [('source',s),('wire',ir),('recovered',out)]:
                    reports=[a.vm(binary,path,r,trace=4096) for r in selected]
                    compare(f'{mut}-{label}',[a.value(r) for r in reports],original,expected)
                    trace=[(r['fuel_used'],a.trace_before(r)) for r in reports]
                    assert not any(r['trace_truncated'] for r in reports)
                    if traces is None:traces=trace
                    else:assert trace==traces;count('trace')
                    for row,rep in zip(selected,reports):
                        expected_calls=oracle(row.name,row.args,mut)[1]
                        actual=[n for n,pc,*_ in a.trace_before(rep) if pc==0 and n in ('first','second','fourth','chosen')]
                        assert actual==expected_calls,(row,actual,expected_calls);count('calls-exact-order')
                if i==0:
                    subset=[r for r in selected if r.args[0] in (a.MIN,0,a.MAX) and r.args[1] in (0,1)]
                    collapse=lambda x:'arithmetic_trap' if type(x) is str else x
                    for target in ('c','rust','go','python'):
                        compare(f'{mut}-native-{target}',tr.native_results(binary,ir,subset,target,cc,rustc,go),[collapse(x.result) for x in subset],[collapse(oracle(x.name,x.args,mut)[0]) for x in subset])
        p=root/'bad.dur';dest=root/'bad.durir'
        for text in BAD:
            p.write_text(text);typed('ir',p,'--out',dest,reject=True);assert p.read_text()==text and not dest.exists();count('refusal')
        # Constructor evaluation may not evade the expanded scalar call cost bound.
        heavy='enum E{V(int),N} int leaf(int x){return x;}'
        last='leaf'
        for i in range(19):
            name=f'fan{i}';heavy+=f'int {name}(int x){{return {last}(x)+{last}(x);}}';last=name
        heavy+=f'int main(){{E e=E::V({last}(1));match(e){{_=>{{return 42;}}}}}}'
        p.write_text(heavy);typed('ir',p,'--out',dest,reject=True);assert not dest.exists();count('expanded-cost-refusal')
        # Independent literal first-fault order is also tested where both arguments discarded.
        for args,want in [('1/0,9223372036854775807+1','division_by_zero'),('9223372036854775807+1,1/0','overflow')]:
            p.write_text('enum E{V(int,int),N}int main(){E e=E::V('+args+');match(e){_=>{return 42;}}}')
            assert a.value(a.vm(binary,p,CASE('main',(),want)))==want;count('first-fault')
        # Variant with no payload and Bool payload match arms.
        for text,want in [
            ('enum E{V(int),B(bool),N}int main(){E e=E::N;match(e){E::V(x)=>{return 1/0;},E::B(b)=>{return 1<<64;},E::N=>{return 42;}}}',42),
            ('enum E{V(int),B(bool),N}bool f(bool x){E e=E::B(x);match(e){E::B(b)=>{return !b;},_=>{return false;}}}int main(){if(f(false)){return 42;}else{return 0;}}',42),
            ('enum E{V(int),B,C,D,F,G,H,I}int main(){E e=E::I;match(e){E::V(x)=>{return 1/0;},_=>{return 42;}}}',42)]:
            p.write_text(text);assert a.value(a.vm(binary,p,CASE('main',(),want)))==want;count('bounds-bool-nullary')
    return {'binary_sha256':a.sha(binary.read_bytes()),'reference_sha256':a.sha(reference.read_bytes()),'counts':counts,'observations':stats,'proof':False}
if __name__=='__main__':
    p=argparse.ArgumentParser()
    for flag in ('dur','reference','report'):p.add_argument('--'+flag,type=Path,required=True)
    for flag in ('rustc','go'):p.add_argument('--'+flag,required=True)
    p.add_argument('--cc',default='cc');p.add_argument('--reference-supports-payload',action='store_true');x=p.parse_args()
    res=qualify(x.dur,x.reference,x.cc,x.rustc,x.go,x.reference_supports_payload);x.report.write_text(json.dumps(res,indent=2)+'\n')
