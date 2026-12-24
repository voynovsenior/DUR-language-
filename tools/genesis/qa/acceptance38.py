#!/usr/bin/env python3
"""Independent finite dynamic payload enum evaluation, call order and traps."""
import argparse,itertools,json,sys,tempfile
from pathlib import Path
import acceptance32 as a
import acceptance36
import acceptance37
from acceptance34 import checked_invoke
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import trinity_ir8 as tr
CASE=a.Case
EDGES=(a.MIN,a.MIN+1,-1,0,1,7,41,a.MAX-1,a.MAX)
DIVISORS=(a.MIN,-1,0,1,3)
def oracle(name,args,mut=False):
    flag,x,y,z=args
    seen=['initial1']
    try:
        a.checked(x+1)
        seen.append('initial2');a.quotient(100,y)
        seen.append('condition')
        if name=='nullary' and flag:return 42,seen
        if flag:
            seen.append('yes1');v=a.checked(z*2)
            seen.append('yes2');w=a.quotient(10,z)
        else:
            seen.append('no1');v=a.checked(z-1)
            seen.append('no2');w=a.checked(-y)
        if name=='wild':return 42,seen
        seen.append('chosen')
        return (v|w if mut else v^w),seen
    except a.Trap as e:return str(e),seen
def source(layout,reverse,init,mut):
    head='enum E{'+','.join(layout)+'} int initial1(int n){return n+1;} int initial2(int n){return 100/n;} bool condition(bool b){return b;} int yes1(int n){return n*2;} int yes2(int n){return 10/n;} int no1(int n){return n-1;} int no2(int n){return -n;} int chosen(int n){return n;}'
    decl=f'mut E e=E::{init}(initial1(x),initial2(y));'
    yes='e=E::A(yes1(z),yes2(z));'
    no='e=E::B(no1(z),no2(y));'
    def select(y):return decl+'if(condition(b)){'+y+'}else{'+no+'}'
    selected=lambda n:'E::'+n+'(v,w)=>{return chosen(v'+('|' if mut else '^')+'w);}'
    arms=[selected('A'),selected('B'),'E::I(i,j)=>{return 1/0;}','E::N=>{return 1<<64;}']
    if reverse:arms.reverse()
    return head+'int full(bool b,int x,int y,int z){'+select(yes)+'match(e){'+','.join(arms)+'}}int wild(bool b,int x,int y,int z){'+select(yes)+'match(e){E::I(i,j)=>{return 1/0;},_=>{return 42;}}}int nullary(bool b,int x,int y,int z){'+select('e=E::N;')+'match(e){'+selected('B')+',_=>{return 42;}}}int main(){return full(true,0,1,1);}'
BAD=[
 'enum E{A(int),B} int main(){mut E e=E::A(42);match(e){_=>{return 42;}}}',
 'enum E{A(int),B} int main(){mut E e=E::A(42);if(true){e=E::A(1);}else{e=E::B;}if(true){e=E::B;}else{e=E::A(2);}match(e){_=>{return 42;}}}',
 'enum E{A(int),B} int main(){mut E e=E::A(42);if(true){e=E::A(1);e=E::B;}else{e=E::B;}match(e){_=>{return 42;}}}',
 'enum E{A(int),B} int main(){mut E e=E::A(42);if(true){e=E::A(1);}else{}match(e){_=>{return 42;}}}',
 'enum E{A(int),B} int main(){mut E e=E::A(42);if(true){e=E::A(1);}else{e=E::B;}match(e){E::A(x)=>{return x;}}}',
 'enum E{A(int),B} int main(){mut E e=E::A(42);if(true){e=E::A(1);}else{e=E::B;}match(e){E::A(x)=>{int z=x;return z;},_=>{return 42;}}}',
 'enum E{A(int),B} int f(bool b){mut E e=E::A(42);if(b){e=E::A(1);}else{e=E::B;}match(e){E::A(x)=>{return f(b);},_=>{return 42;}}}int main(){return f(true);}',
 'enum E{A(int),B} int f(bool b){mut E e=E::A(f(b));if(b){e=E::A(1);}else{e=E::B;}match(e){_=>{return 42;}}}int main(){return f(true);}',
 'enum E{A(int),B} int f(bool b){mut E e=E::A(42);if(b){e=E::A(f(b));}else{e=E::B;}match(e){_=>{return 42;}}}int main(){return f(true);}',
 'enum E{A(int),B} int f(int n){mut E e=E::A(n);if(true){e=E::A(1);}else{e=E::B;}match(e){E::A(n)=>{return n;},_=>{return 42;}}}int main(){return f(1);}',
 'enum E{A(int),B} int main(){mut E e=E::A(42);if(true){e=E::A(1);}else{e=E::B;}match(e){E::A(e)=>{return e;},_=>{return 42;}}}',
 'enum E{A(int,int,int,int),B(int,int,int,int),C(int)} int main(){mut E e=E::A(1,2,3,4);if(true){e=E::B(1,2,3,4);}else{e=E::C(2);}match(e){_=>{return 42;}}}',
 'enum E{A(int),B} int main(){mut E e=E::A(42);if(true && false){e=E::A(1);}else{e=E::B;}match(e){_=>{return 42;}}}',
]
def qualify(binary,reference,cc,rustc,go,reference_supports_dynamic_payload=False):
    binary=binary.resolve(strict=True);reference=reference.resolve(strict=True);stats={};counts={}
    def count(k):counts[k]=counts.get(k,0)+1
    def compare(key,values,original,expected):
        assert len(values)==len(expected)==len(original)
        assert all(a.same(x,y) for x,y in zip(values,expected)),(key,[(x,y) for x,y in zip(values,expected) if not a.same(x,y)][:10])
        entry=stats.setdefault(key,{'tested':0,'mismatches':0,'expected_mismatches':0,'unexpected':[]})
        entry['tested']+=len(values);entry['mismatches']+=sum(not a.same(x,y) for x,y in zip(values,original));entry['expected_mismatches']+=sum(not a.same(x,y) for x,y in zip(expected,original))
        assert entry['mismatches']==entry['expected_mismatches']
    with tempfile.TemporaryDirectory(prefix='dur-phase41-dynamic-qa-') as td:
        root=Path(td)
        def typed(*args,exe=binary,reject=False):return checked_invoke([exe,'typed',*args],root,reject=reject)
        old=root/'previous.dur'
        for layout in itertools.permutations(('V(int,int,bool,int)','N','Flag(bool)')):
            old.write_text(acceptance37.source(layout,True,False))
            for args in [('ir',old),('run',old),*[('convert',old,'--to',t) for t in ('c','rust','go','python')]]:
                assert typed(*args)==typed(*args,exe=reference);count('exact-prior-payload')
        old.write_text(acceptance36.program(acceptance36.NAMES,acceptance36.NAMES,True))
        for args in [('ir',old),('run',old),*[('convert',old,'--to',t) for t in ('c','rust','go','python')]]:
            assert typed(*args)==typed(*args,exe=reference);count('exact-prior-fieldless')
        # Carefully pair independent boundary values to cover initial and selected faults.
        triplets=set(itertools.product((a.MIN,0,a.MAX),DIVISORS,(a.MIN,0,1,a.MAX)))
        triplets.update((0,1,z) for z in EDGES);triplets.update((x,1,1) for x in EDGES)
        rows=[CASE(name,(b,x,y,z),oracle(name,(b,x,y,z))[0]) for name,b,(x,y,z) in itertools.product(('full','wild','nullary'),(False,True),sorted(triplets))]
        layouts=[('I(int,int)','A(int,int)','B(int,int)','N'),('N','B(int,int)','I(int,int)','A(int,int)'),('A(int,int)','N','I(int,int)','B(int,int)')]
        for i,layout in enumerate(layouts):
            for mut in (False,True):
                folder=root/f'module-{i}-{mut}';folder.mkdir()
                s=folder/'source.dur';s.write_text(source(layout,i%2,'A' if i==1 else 'I',mut))
                if reference_supports_dynamic_payload:assert typed('ir',s)==typed('ir',s,exe=reference);count('prior-dynamic-wire')
                else:typed('ir',s,exe=reference,reject=True);count('prior-dynamic-refusal')
                ir=folder/'source.durir';ir.write_bytes(typed('ir',s));assert typed('ir',ir)==ir.read_bytes()
                out=folder/'recovered.dur';typed('recover',ir,'--out',out);assert a.structural(typed('ir',out))==a.structural(ir.read_bytes());count('recovery')
                selected=rows if i==0 else [r for r in rows if r.args[1] in (0,a.MAX) and r.args[2] in (0,1) and r.args[3] in (a.MIN,0,1,a.MAX)]
                original=[r.result for r in selected];expected=[oracle(r.name,r.args,mut)[0] for r in selected];traces=None
                helpers=('initial1','initial2','condition','yes1','yes2','no1','no2','chosen')
                for label,path in [('source',s),('wire',ir),('recovered',out)]:
                    reports=[a.vm(binary,path,r,trace=4096) for r in selected]
                    compare(f'{mut}-{label}',[a.value(r) for r in reports],original,expected)
                    trace=[(r['fuel_used'],a.trace_before(r)) for r in reports]
                    assert not any(r['trace_truncated'] for r in reports)
                    if traces is None:traces=trace
                    else:assert trace==traces;count('trace')
                    for row,rep in zip(selected,reports):
                        expected_calls=oracle(row.name,row.args,mut)[1]
                        actual=[n for n,pc,*_ in a.trace_before(rep) if pc==0 and n in helpers]
                        assert actual==expected_calls,(row,actual,expected_calls);count('calls-exact-order')
                if i==0:
                    subset=[r for r in selected if r.args[1] in (0,a.MAX) and r.args[2] in (0,1) and r.args[3] in (0,1)]
                    collapse=lambda x:'arithmetic_trap' if type(x) is str else x
                    for target in ('c','rust','go','python'):
                        compare(f'{mut}-native-{target}',tr.native_results(binary,ir,subset,target,cc,rustc,go),[collapse(x.result) for x in subset],[collapse(oracle(x.name,x.args,mut)[0]) for x in subset])
        p=root/'bad.dur';dest=root/'bad.durir'
        for text in BAD:
            p.write_text(text);typed('ir',p,'--out',dest,reject=True);assert p.read_text()==text and not dest.exists();count('refusal')
        # Eight total payload slots accepted, ninth rejected by BAD above.
        p.write_text('enum E{A(int,int,int,int),B(int,int,int,int)}int main(){mut E e=E::A(1,2,3,4);if(true){e=E::B(10,20,7,5);}else{e=E::A(1,2,3,4);}match(e){E::B(a,b,c,d)=>{return a+b+c+d;},_=>{return 0;}}}')
        assert a.value(a.vm(binary,p,CASE('main',(),42)))==42;count('max-slot-positive')
        # Initial and branch literal first-fault order; no unselected constructor evaluated.
        for initial,yes,no,b,want in [('1/0','42','42','true','division_by_zero'),('9223372036854775807+1','1/0','42','false','overflow'),('0','1/0','42','false',42),('0','42','1/0','true',42)]:
            p.write_text(f'enum E{{A(int),B(int)}}int main(){{mut E e=E::A({initial});if({b}){{e=E::A({yes});}}else{{e=E::B({no});}}match(e){{E::A(v)=>{{return v;}},E::B(w)=>{{return w;}}}}}}')
            assert a.value(a.vm(binary,p,CASE('main',(),want)))==want;count('first-fault')
    return {'binary_sha256':a.sha(binary.read_bytes()),'reference_sha256':a.sha(reference.read_bytes()),'counts':counts,'observations':stats,'proof':False}
if __name__=='__main__':
    p=argparse.ArgumentParser()
    for flag in ('dur','reference','report'):p.add_argument('--'+flag,type=Path,required=True)
    for flag in ('rustc','go'):p.add_argument('--'+flag,required=True)
    p.add_argument('--cc',default='cc');p.add_argument('--reference-supports-dynamic-payload',action='store_true');x=p.parse_args()
    res=qualify(x.dur,x.reference,x.cc,x.rustc,x.go,x.reference_supports_dynamic_payload);x.report.write_text(json.dumps(res,indent=2)+'\n')
