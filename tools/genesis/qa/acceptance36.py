#!/usr/bin/env python3
"""Independent fieldless nominal enum/match selection, finite evidence only."""
import argparse, itertools, json, tempfile, sys
from pathlib import Path
import acceptance32 as a
import acceptance33
import acceptance34
import acceptance35
from acceptance34 import checked_invoke
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import trinity_ir8 as tr
CASE=a.Case
NAMES=('Alpha','Beta','Gamma')
EDGES=(a.MIN,a.MIN+1,-9,-1,0,1,7,41,a.MAX-1,a.MAX)
def oracle(tag,x,mut=False):
    if tag=='Alpha':
        try:return a.checked(x+(-1 if mut else 1))
        except a.Trap as exc:return str(exc)
    if tag=='Beta':return 'division_by_zero'
    if tag=='Gamma':
        try:return a.checked(-x)
        except a.Trap as exc:return str(exc)
    raise ValueError(tag)
def program(layout,order,wildcard,mut=False):
    if wildcard: arms=order[:-1]+('_',)
    else:arms=order
    arm=lambda n: 'E::'+n if n!='_' else '_'
    ret=lambda n:'x'+('-1' if mut else '+1') if n=='Alpha' else '1/0' if n=='Beta' else '-x'
    tail='match(s){'+','.join(arm(n)+'=>{return '+ret(order[i])+';}' for i,n in enumerate(arms))+'}'
    source='enum E{'+','.join(layout)+'}'
    source+='bool cond(bool b){return b;}'
    source+='int choose(bool b,int x){mut E s=E::Gamma;if(cond(b)){s=E::Alpha;}else{s=E::Beta;}'+tail+'}'
    for i,n in enumerate(NAMES):source+=f'int ctor{i}(int x){{E s=E::{n};'+tail+'}'
    return source+'int main(){return choose(true,41);}'
BAD=[
 'enum E{A} int main(){E e=E::A;match(e){_=>{return 42;}}}',
 'enum E{A,B,C,D,F,G,H,I,J} int main(){E e=E::A;match(e){_=>{return 42;}}}',
 'enum E{A(int),B} int main(){E e=E::A(2);match(e){E::A(x)=>{return x;},_=>{return 0;}}}',
 'enum E{A,B} int main(){E e=E::A;match(e){E::A=>{return 42;}}}',
 'enum E{A,B} int main(){E e=E::A;match(e){E::A=>{return 1;},E::A=>{return 2;},_=>{return 0;}}}',
 'enum E{A,B} int main(){E e=E::A;match(e){_=>{return 1;},E::B=>{return 2;}}}',
 'enum E{A,B} int main(){E e=E::A;match(e){E::A=>{return 1;},_=>{return true;}}}',
 'enum E{A,B} int main(){E e=E::A;match(e){_=>{int a=1;return a;}}}',
 'enum E{A,B} int main(){auto e=E::A;match(e){_=>{return 42;}}}',
 'enum E{A,B} int main(){int i=0;E e=E::A;match(e){_=>{return i;}}}',
 'enum E{A,B} int main(){E e=E::A;match(e){_=>{return e;}}}',
 'enum E{A,B} int main(){E e=E::A;E f=E::B;match(e){_=>{return 42;}}}',
 'enum E{A,B} int f(E e){match(e){_=>{return 0;}}}int main(){return f(E::A);}',
 'enum E{A,B} E f(){return E::A;}int main(){return 0;}',
 'enum E{A,B} int main(){return 42;}',
 'enum E{A,B} enum F{A,B} int main(){E e=E::A;match(e){_=>{return 42;}}}',
 'enum E{A,B} enum F{A,B} int main(){mut E e=E::A;if(true){e=F::B;}else{e=E::A;}match(e){_=>{return 42;}}}',
 'enum E{A,B} int main(){mut E e=E::A;if(true){e=E::B;}else{e=E::A;}if(true){e=E::A;}else{e=E::B;}match(e){_=>{return 42;}}}',
 'enum E{A,B} int main(){mut E e=E::A;if(true){e=E::B;}else{}match(e){_=>{return 42;}}}',
 'enum E{A,B} struct R{int x;} int main(){E e=E::A;match(e){_=>{return 42;}}}',
]
def qualify(binary,reference,cc,rustc,go,reference_supports_enums=False,candidate_supports_payload=False,reference_supports_payload=False):
    binary=binary.resolve(strict=True);reference=reference.resolve(strict=True)
    stats={};counts={}
    def count(k):counts[k]=counts.get(k,0)+1
    def compare(key,values,original,expected):
        assert len(values)==len(expected)==len(original)
        assert all(a.same(x,y) for x,y in zip(values,expected)),(key,[(x,y) for x,y in zip(values,expected) if not a.same(x,y)][:10])
        old=stats.setdefault(key,{'tested':0,'mismatches':0,'expected_mismatches':0,'unexpected':[]})
        old['tested']+=len(values);old['mismatches']+=sum(not a.same(x,y) for x,y in zip(values,original));old['expected_mismatches']+=sum(not a.same(x,y) for x,y in zip(expected,original))
        assert old['mismatches']==old['expected_mismatches']
    with tempfile.TemporaryDirectory(prefix='dur-phase39-enum-qa-') as td:
        root=Path(td)
        def typed(*args,exe=binary,reject=False):return checked_invoke([exe,'typed',*args],root,reject=reject)
        old=root/'previous.dur'
        for source in (acceptance33.NESTED,acceptance34.program(),acceptance35.program(),acceptance35.program(two=True)):
            old.write_text(source)
            for args in [('ir',old),('run',old),*[('convert',old,'--to',t) for t in ('c','rust','go','python')]]:
                assert typed(*args)==typed(*args,exe=reference);count('exact-prior')
        layouts=list(itertools.permutations(NAMES))
        rows=[CASE('choose',(b,x),oracle('Alpha' if b else 'Beta',x)) for b,x in itertools.product((False,True),EDGES)]+[CASE(f'ctor{i}',(x,),oracle(n,x)) for i,n in enumerate(NAMES) for x in EDGES]+[CASE('main',(),42)]
        def expect(row,mut=False):
            if row.name=='main':return oracle('Alpha',41,mut)
            if row.name=='choose':return oracle('Alpha' if row.args[0] else 'Beta',row.args[1],mut)
            return oracle(NAMES[int(row.name[-1])],row.args[0],mut)
        for k,layout in enumerate(layouts):
            order=layouts[(k+2)%len(layouts)]
            for wildcard in (False,True):
                for mut in (False,True):
                    folder=root/f'module-{k}-{wildcard}-{mut}';folder.mkdir()
                    s=folder/'source.dur';s.write_text(program(layout,order,wildcard,mut))
                    if reference_supports_enums:
                        assert typed('ir',s)==typed('ir',s,exe=reference);count('prior-enum-wire')
                    else:typed('ir',s,exe=reference,reject=True);count('prior-enum-refusal')
                    ir=folder/'source.durir';ir.write_bytes(typed('ir',s));assert typed('ir',ir)==ir.read_bytes()
                    out=folder/'recovered.dur';typed('recover',ir,'--out',out);assert a.structural(typed('ir',out))==a.structural(ir.read_bytes());count('recovery')
                    original=[x.result for x in rows];expected=[expect(x,mut) for x in rows];traces=None
                    for label,path in [('source',s),('wire',ir),('recovered',out)]:
                        reports=[a.vm(binary,path,x,trace=4096) for x in rows]
                        compare(f'{mut}-{label}',[a.value(r) for r in reports],original,expected)
                        trace=[(r['fuel_used'],a.trace_before(r)) for r in reports]
                        assert not any(r['trace_truncated'] for r in reports)
                        if traces is None:traces=trace
                        else:assert trace==traces;count('trace')
                        for row,rep in zip(rows,reports):
                            if row.name=='choose':assert sum(n=='cond' and pc==0 for n,pc,*_ in a.trace_before(rep))==1;count('condition-once')
                    if k in (0,5):
                        subset=[x for x in rows if x.name=='main' or x.args[-1] in (a.MIN,0,41,a.MAX)]
                        collapse=lambda x:'arithmetic_trap' if type(x) is str else x
                        for target in ('c','rust','go','python'):
                            compare(f'{mut}-native-{target}',tr.native_results(binary,ir,subset,target,cc,rustc,go),[collapse(x.result) for x in subset],[collapse(expect(x,mut)) for x in subset])
        bad=root/'bad.dur';dest=root/'bad.durir'
        for src in BAD:
            bad.write_text(src)
            if candidate_supports_payload and src=='enum E{A(int),B} int main(){E e=E::A(2);match(e){E::A(x)=>{return x;},_=>{return 0;}}}':
                wd=root/'payload-admitted';wd.mkdir()
                wire=wd/'wire.durir';wire.write_bytes(typed('ir',bad));assert typed('ir',wire)==wire.read_bytes()
                if reference_supports_payload:
                    assert typed('ir',bad,exe=reference)==wire.read_bytes();count('payload-prior-wire')
                else:typed('ir',bad,exe=reference,reject=True);count('payload-prior-refusal')
                rec=wd/'recovered.dur';typed('recover',wire,'--out',rec);assert a.structural(typed('ir',rec))==a.structural(wire.read_bytes())
                row=CASE('main',(),2)
                for path in (bad,wire,rec):assert a.value(a.vm(binary,path,row))==2;count('payload-admitted-vm')
                for target in ('c','rust','go','python'):assert tr.native_results(binary,wire,[row],target,cc,rustc,go)==[2];count('payload-admitted-native')
            else:typed('ir',bad,'--out',dest,reject=True);assert bad.read_text()==src and not dest.exists();count('refusal')
        # Upper bound on constructors and module enum count is tested independently.
        for n in (2,8):
            names=tuple('V'+str(i) for i in range(n));src='enum E{'+','.join(names)+'}int main(){E e=E::'+names[-1]+';match(e){E::'+names[0]+'=>{return 0;},_=>{return 42;}}}'
            bad.write_text(src);assert a.value(a.vm(binary,bad,CASE('main',(),42)))==42;count('vertex-bound-positive')
        def many(n):
            return ''.join(f'enum E{i}{{A,B}} int f{i}(){{E{i} s=E{i}::B;match(s){{E{i}::A=>{{return 0;}},_=>{{return 42;}}}}}}' for i in range(n))+'int main(){return f0();}'
        bad.write_text(many(8));assert a.value(a.vm(binary,bad,CASE('main',(),42)))==42;count('module-bound-positive')
        bad.write_text(many(9));typed('ir',bad,'--out',dest,reject=True);assert not dest.exists();count('module-bound-refusal')
        # Selected return must preserve first arithmetic fault, including unselected alternate traps.
        for ret,want in [('(1/0)+(9223372036854775807+1)','division_by_zero'),('(9223372036854775807+1)+(1/0)','overflow')]:
            bad.write_text('enum E{A,B}int main(){E e=E::A;match(e){E::B=>{return 1<<64;},E::A=>{return '+ret+';}}}')
            assert a.value(a.vm(binary,bad,CASE('main',(),want)))==want;count('first-fault')
    return {'binary_sha256':a.sha(binary.read_bytes()),'reference_sha256':a.sha(reference.read_bytes()),'counts':counts,'observations':stats,'proof':False}
if __name__=='__main__':
    p=argparse.ArgumentParser()
    for flag in ('dur','reference','report'):p.add_argument('--'+flag,type=Path,required=True)
    for flag in ('rustc','go'):p.add_argument('--'+flag,required=True)
    p.add_argument('--cc',default='cc');p.add_argument('--reference-supports-enums',action='store_true');p.add_argument('--candidate-supports-payload',action='store_true');p.add_argument('--reference-supports-payload',action='store_true');x=p.parse_args()
    res=qualify(x.dur,x.reference,x.cc,x.rustc,x.go,x.reference_supports_enums,x.candidate_supports_payload,x.reference_supports_payload);x.report.write_text(json.dumps(res,indent=2)+'\n')
