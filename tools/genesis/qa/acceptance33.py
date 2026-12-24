#!/usr/bin/env python3
"""Independent bounded branch-join mutable scalar differential on IR8."""
from __future__ import annotations
import argparse,collections,itertools,json,sys,tempfile
from pathlib import Path
import acceptance32 as a
Case=a.Case;MIN=a.MIN;MAX=a.MAX;EDGES=a.EDGES;BOOL=a.BOOL
Trap=a.Trap;checked=a.checked;quotient=a.quotient;shift=a.shift
same=a.same
NESTED='''bool cond(bool c){return c;}
int divide(int a,int b){return a/b;}
int twice(int a){return a+a;}
int pick(bool c,int a,int b){mut int x=a;if(cond(c)){x+=b;}else{x-=b;}return x;}
bool boolmerge(bool c,bool a,bool b){mut bool x=a;if(cond(c)){x=!x;}else{x=b;}return x!=a;}
int arithcond(int a,int b){mut int x=a;if(divide(a,b)>0){x=42;}else{x=0;}x+=1;return x;}
int skipped(bool c,int a,int b){mut int x=a;if(c){x+=1;}else{x=a/b;}x*=2;return x;}
int snap(bool c,int a,int b){mut int x=a;mut int y=b;int old=x;if(c){x^=y;y=x;}else{x&=y;y^=x;}x|=y;return x^old;}
int once(bool c,int a){mut int x=a;if(cond(c)){x+=1;}else{x-=1;}x=twice(x);return x;}
int empty(bool c,int a){mut int x=a;if(c){x+=1;}return x;}
int late(bool c,int a,int b){mut int x=a;if(c){x=a/b;}else{x<<=b;}x+=1;return x;}
int main(){return pick(true,20,22);}
'''
MONOMORPH='''bool cond(bool c){return c;}
int divide(int a,int b){return a/b;}
int twice(int a){return a+a;}
int pickyes(int a,int b){return a+b;}
int pickno(int a,int b){return a-b;}
int pick(bool c,int a,int b){if(cond(c)){return pickyes(a,b);}else{return pickno(a,b);}}
bool boolmerge(bool c,bool a,bool b){if(cond(c)){return (!a)!=a;}else{return b!=a;}}
int arithcond(int a,int b){if(divide(a,b)>0){return 43;}else{return 1;}}
int skipyes(int a){int x=a+1;return x*2;}
int skipno(int a,int b){int x=a/b;return x*2;}
int skipped(bool c,int a,int b){if(c){return skipyes(a);}else{return skipno(a,b);}}
int snapyes(int a,int b){int x=a^b;int y=x;int z=x|y;return z^a;}
int snapno(int a,int b){int x=a&b;int y=b^x;int z=x|y;return z^a;}
int snap(bool c,int a,int b){if(c){return snapyes(a,b);}else{return snapno(a,b);}}
int onceyes(int a){int x=a+1;return twice(x);}
int onceno(int a){int x=a-1;return twice(x);}
int once(bool c,int a){if(cond(c)){return onceyes(a);}else{return onceno(a);}}
int empty(bool c,int a){if(c){return a+1;}else{return a;}}
int lateyes(int a,int b){int x=a/b;return x+1;}
int lateno(int a,int b){int x=a<<b;return x+1;}
int late(bool c,int a,int b){if(c){return lateyes(a,b);}else{return lateno(a,b);}}
int main(){return pick(true,20,22);}
'''
def oracle(name,args,mutant=False):
    try:
        if name=='cond':return args[0]
        if name=='divide':return quotient(*args)
        if name=='twice':return checked(args[0]*2)
        if name=='pick':
            c,x,b=args
            return checked(x+b) if c!=mutant else checked(x-b)
        if name=='boolmerge':
            c,x,b=args;old=x
            if c:x=not x
            else:x=b
            return x!=old
        if name=='arithcond':
            a,b=args;x=a
            if quotient(a,b)>0:x=42
            else:x=0
            return checked(x+1)
        if name=='skipped':
            c,x,b=args
            if c:x=checked(x+1)
            else:x=quotient(x,b)
            return checked(x*2)
        if name=='snap':
            c,x,y=args;old=x
            if c:x=x^y;y=x
            else:x=x&y;y=y^x
            x=x|y
            return x^old
        if name=='once':
            c,x=args;x=checked(x+1) if c else checked(x-1)
            return checked(x*2)
        if name=='empty':
            c,x=args
            if c:x=checked(x+1)
            return x
        if name=='late':
            c,x,b=args
            if c:x=quotient(x,b)
            else:x=shift(x,b)
            return checked(x+1)
        if name=='main':return -2 if mutant else 42
    except Trap as exc:return str(exc)
    raise ValueError(name)
def cases():
    ed=EDGES;bo=BOOL;shifts=(-1,0,1,2,7,31,32,62,63,64,MAX)
    sigs={'cond':(bo,),'divide':(ed,ed),'twice':(ed,),'pick':(bo,ed,ed),'boolmerge':(bo,bo,bo),'arithcond':(ed,ed),'skipped':(bo,ed,ed),'snap':(bo,ed,ed),'once':(bo,ed),'empty':(bo,ed),'late':(bo,ed,shifts),'main':()}
    return [Case(n,args,oracle(n,args)) for n,ds in sigs.items() for args in itertools.product(*ds)]
def representative(rows):
    out=[]
    for n in dict.fromkeys(r.name for r in rows):
        group=[r for r in rows if r.name==n];indices={0,len(group)//2,len(group)-1}
        changed=[i for i,r in enumerate(group) if not same(r.result,oracle(r.name,r.args,True))]
        if changed:indices.update((changed[0],changed[-1]))
        for trap in ('overflow','division_by_zero','invalid_shift'):
            i=next((i for i,r in enumerate(group) if r.result==trap),None)
            if i is not None:indices.add(i)
        out.extend(group[i] for i in sorted(indices))
    return out
def mutant(source,mono=False):
    old='if(cond(c)){return pickyes(a,b);}else{return pickno(a,b);}' if mono else 'if(cond(c)){x+=b;}else{x-=b;}'
    new='if(cond(c)){return pickno(a,b);}else{return pickyes(a,b);}' if mono else 'if(cond(c)){x-=b;}else{x+=b;}'
    if source.count(old)!=1:raise ValueError('mutation marker mismatch')
    return source.replace(old,new,1)
NESTED_BAD=[
 'int main(){mut int x=1;if(true){x=42;return x;}else{x=2;}return x;}',
 'int main(){mut int x=1;if(true){x=2;if(true){x=3;}}else{x=4;}return x;}',
 'int main(){mut int x=1;if(true){x=2;}else{x=3;}if(true){x=42;}else{x=0;}return x;}',
 'int main(){mut int x=1;if(true){int y=42;x=y;}else{x=2;}return x;}',
 'int main(){mut int x=1;mut ref int p=mut ref x;if(true){x=42;}else{x=0;}return *p;}',
 'int main(){mut int x=1;if(true){x=true;}else{x=0;}return x;}',
 'int main(){mut auto x=1;if(true){x=42;}else{x=0;}return x;}',
 'int main(){mut int x=1;int genesis_join_0_0=1;if(true){x=42;}else{x=0;}return x;}',
 'int main(){mut int x=1;int genesis_join_arg_0_0_0=1;if(true){x=42;}else{x=0;}return x;}',
 'int genesis_join_1_0(){return 0;} int main(){mut int x=1;if(true){x=42;}else{x=0;}return x;}',
 'int main(){mut bool x=false;if(true){x=true&&false;}else{x=true;}if(x){return 1;}else{return 42;}}',
 'int main(){mut int x=1;if(true){x=2;}else{x=3;}while(x<42){x+=1;}return x;}',
 'int main(){mut int x=1;int y=0;if(true){y=42;}else{x=0;}return x;}',
 'int main(){mut int x=1;if(true){x=42;}else{x=false;}return x;}',
 'int main(){mut int x=1;int[1] a=[42];if(true){x=a[0];}else{x=0;}return x;}',
 'int main(){mut int x=1;Tuple<int> t=(42,);if(true){x=t.0;}else{x=0;}return x;}',
 'struct R{int a;} int main(){mut int x=1;R r=R{a:42};if(true){x=r.a;}else{x=0;}return x;}',
 'T id<T>(T a){return a;} int main(){mut int x=1;if(true){x=id::<int>(42);}else{x=0;}return x;}',
 'int main(){mut int x=1;if(true){x=2;}else{x=3;}mut auto y=x;return y;}',
 'int main(){mut int x=1;if(true){x=2;}else{x=3;}if(true){x=42;return x;}else{return 0;}}',
]
def capture_bound(n):return 'int main(){mut int x=1;'+''.join(f'int p{i}=0;' for i in range(1,n))+'if(true){x=42;}else{x=0;}return x;}'
def arm_bound(n):return 'int main(){mut int x=0;if(true){'+'x+=1;'*n+'}else{x=1;}return x;}'
def join_bound(n):return ''.join(f'int f{i}(){{mut int x=0;if(true){{x=42;}}else{{x=0;}}return x;}}' for i in range(n))+'int main(){return f0();}'
def prefix_bound(n):return 'int main(){mut int x=0;'+'x+=1;'*(n-1)+'if(true){x+=1;}else{x=0;}return x;}'
def continuation_bound(n):return 'int main(){mut int x=0;if(true){x=1;}else{x=0;}'+'x+=1;'*n+'return x;}'
def function_bound(n):return ''.join(f'int f{i}(){{return {i};}}' for i in range(n-1))+'int main(){mut int x=0;if(true){x=42;}else{x=0;}return x;}'
def qualify(binary,reference,cc,rustc,go,skip_native=False,reference_supports_joins=False,candidate_supports_sequential_joins=False,reference_supports_sequential_joins=False):
    binary=binary.resolve(strict=True);reference=reference.resolve(strict=True)
    counts=collections.Counter();observations={};rows=cases();subset=representative(rows)
    def check(ok,k,d):
        if not ok:raise AssertionError((k,d))
        counts[k]+=1
    with tempfile.TemporaryDirectory(prefix='dur-ir8-root-join-') as td:
        root=Path(td)
        def typed(*args,exe=binary,reject=False):return a.invoke([exe,'typed',*args],root,reject=reject)
        old=root/'previous-shapes.dur'
        import acceptance28 as prev, acceptance29 as previous, acceptance30 as records, acceptance31 as arrays
        for source in (prev.TUPLE,previous.NESTED,previous.MONOMORPH,records.NESTED,arrays.NESTED,a.NESTED):
            old.write_text(source)
            for args in [('ir',old),('run',old),*[('convert',old,'--to',x) for x in ('c','rust','python','go')]]:
                check(typed(*args)==typed(*args,exe=reference),'old-profile-bytes',args[0])
        old.write_text(NESTED)
        if reference_supports_joins:
            for args in [('ir',old),('run',old),*[('convert',old,'--to',x) for x in ('c','rust','python','go')]]:
                check(typed(*args)==typed(*args,exe=reference),'prior-join-bytes',args[0])
        else:typed('ir',old,exe=reference,reject=True);check(True,'baseline','prior join refusal')
        def compare(route,name,vals,selected,mutation,collapsed=False):
            def collapse(x):return 'arithmetic_trap' if collapsed and type(x) is str else x
            orig=[collapse(r.result) for r in selected];expect=[collapse(oracle(r.name,r.args,mutation)) for r in selected]
            desired={i for i,(x,y) in enumerate(zip(orig,expect)) if not same(x,y)}
            diff={i for i,(x,y) in enumerate(zip(orig,vals)) if not same(x,y)}
            wrong={i for i,(x,y) in enumerate(zip(expect,vals)) if not same(x,y)}
            check(len(vals)==len(selected) and diff==desired and not wrong,'equivalence',(name,sorted(wrong)[:10],sorted(diff^desired)[:10]))
            route[name]={'tested':len(vals),'expected_mismatches':len(desired),'mismatches':len(diff),'unexpected':[]}
        for mutation in (False,True):
            wd=root/('mutant' if mutation else 'positive');wd.mkdir()
            src=wd/'source.dur';src.write_text(mutant(NESTED) if mutation else NESTED)
            mono=wd/'scalar.dur';mono.write_text(mutant(MONOMORPH,True) if mutation else MONOMORPH)
            ir=wd/'source.durir';ir.write_bytes(typed('ir',src));check(ir.read_bytes().startswith(b'DURIR 8 i64-bool-checked\n') and typed('ir',ir)==ir.read_bytes(),'wire','canonical IR8')
            check(typed('ir',mono).startswith(b'DURIR 8 i64-bool-checked\n'),'monomorph','independent scalar terminal program')
            restored=wd/'restored.dur';typed('recover',ir,'--out',restored);check(a.structural(typed('ir',restored))==a.structural(ir.read_bytes()),'recovery','exact IR8 structure')
            route={};values=[[],[],[],[]]
            for row in rows:
                reports=[a.vm(binary,path,row,trace=128) for path in (src,ir,mono,restored)]
                check(reports[0]==reports[1],'wire-trace',row)
                for i,report in enumerate(reports):
                    values[i].append(a.value(report))
                    if i!=2:check(report['fuel_used']==reports[0]['fuel_used'] and a.trace_before(report)==a.trace_before(reports[0]),'fuel-trace',(row,i))
                if row.name in ('pick','boolmerge','arithcond','skipped','snap','once','empty','late'):
                    before=a.trace_before(reports[0]);active={name for name,pc,op,fuel in before if name.startswith('genesis_join_')}
                    condition_trap=row.name=='arithcond' and type(oracle('divide',row.args)) is str
                    check(len(active)==(0 if condition_trap else 1),'selected-arm',(row,active))
                    if row.name in ('pick','boolmerge','once'):check(sum(name=='cond' and pc==0 for name,pc,op,fuel in before)==1,'condition-once',row)
                    if row.name=='arithcond':check(sum(name=='divide' and pc==0 for name,pc,op,fuel in before)==1,'condition-once',row)
                    if row.name=='once':
                        c,x=row.args
                        try:checked(x+1 if c else x-1);want=1
                        except Trap:want=0
                        check(sum(name=='twice' and pc==0 for name,pc,op,fuel in before)==want,'continuation-once',row)
                check(not reports[0]['trace_truncated'],'trace-complete',row)
            for name,vals in zip(('vm_source','vm_ir','vm_scalar_monomorph','vm_recovered'),values):compare(route,name,vals,rows,mutation)
            if not skip_native:
                sys.path.insert(0,str(Path(__file__).resolve().parents[1]));import trinity_ir8 as tr
                original=tr.BOOL_FNS;tr.BOOL_FNS={'cond','boolmerge'}
                try:
                    for target in ['c','rust','python']+(['go'] if go else []):compare(route,'native_'+target,tr.native_results(binary,ir,subset,target,cc,rustc,go),subset,mutation,True)
                finally:tr.BOOL_FNS=original
            observations[wd.name]=route
        bad=root/'bad-source.dur';dest=root/'bad-output.durir'
        for source in NESTED_BAD:
            bad.write_text(source)
            if candidate_supports_sequential_joins and source=='int main(){mut int x=1;if(true){x=2;}else{x=3;}if(true){x=42;}else{x=0;}return x;}':
                check(a.value(a.vm(binary,bad,Case('main',(),42)))==42,'sequential-admitted',source)
                if reference_supports_sequential_joins:
                    check(typed('ir',bad)==typed('ir',bad,exe=reference),'sequential-prior-bytes',source)
                else:typed('ir',bad,exe=reference,reject=True);check(True,'sequential-prior-refusal',source)
            else:typed('ir',bad,'--out',dest,reject=True);check(not dest.exists() and bad.read_text()==source,'refusal',source)
        for src,want in [
            ('int main(){mut int x=1;if(true){x=1/0;}else{x=42;}x=9223372036854775807+1;return x;}','division_by_zero'),
            ('int main(){mut int x=1;if(false){x=1/0;}else{x=42;}x=9223372036854775807+1;return x;}','overflow'),
            ('int main(){mut int x=1;if(true){x=1<<64;}else{x=42;}x=1/0;return x;}','invalid_shift'),
            ('int main(){mut int x=1;if(false){x=1<<64;}else{x=42;}x=1/0;return x;}','division_by_zero'),
            ('int main(){mut int x=1/0;if(true){x=1<<64;}else{x=42;}return x;}','division_by_zero'),
        ]:
            bad.write_text(src);check(a.value(a.vm(binary,bad,Case('main',(),want)))==want,'order-counterexample',want)
        for gen,limits,want in [(capture_bound,(16,17),42),(arm_bound,(32,33),32),(join_bound,(8,9),42),(prefix_bound,(32,33),32),(continuation_bound,(32,33),33),(function_bound,(126,127),42)]:
            for i,n in enumerate(limits):
                bad.write_text(gen(n))
                if i==0:check(a.value(a.vm(binary,bad,Case('main',(),want)))==want,'bound',(gen.__name__,n))
                else:typed('ir',bad,'--out',dest,reject=True);check(not dest.exists(),'bound',(gen.__name__,n))
    return {'binary_sha256':a.sha(binary.read_bytes()),'reference_sha256':a.sha(reference.read_bytes()),'counts':dict(counts),'vectors':len(rows),'reexport_vectors':len(subset),'observations':observations,'proof':False}
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--dur',type=Path,required=True);p.add_argument('--reference',type=Path,required=True);p.add_argument('--cc',default='cc');p.add_argument('--rustc',default='rustc');p.add_argument('--go');p.add_argument('--skip-native',action='store_true');p.add_argument('--reference-supports-joins',action='store_true');p.add_argument('--candidate-supports-sequential-joins',action='store_true');p.add_argument('--reference-supports-sequential-joins',action='store_true');p.add_argument('--report',type=Path)
    args=p.parse_args();result=qualify(args.dur,args.reference,args.cc,args.rustc,args.go,args.skip_native,args.reference_supports_joins,args.candidate_supports_sequential_joins,args.reference_supports_sequential_joins);text=json.dumps(result,sort_keys=True,indent=2)+'\n'
    if args.report:
        with args.report.open('x') as file:file.write(text)
    print(text,end='')
