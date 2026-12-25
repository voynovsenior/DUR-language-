#!/usr/bin/env python3
"""Independent bounded literal range-for state/iteration/fuel differential."""
from __future__ import annotations
import argparse,collections,itertools,json,subprocess,sys,tempfile
from pathlib import Path
import acceptance32 as a
Case=a.Case;MIN=a.MIN;MAX=a.MAX;EDGES=a.EDGES;BOOL=a.BOOL
# Eight root loops, each with a separate bounded domain.
SPECS=[
 ('add','int x','int',1,4,'mut int s=x;','s+=twice(i);','return s;'),
 ('signed','int x,bool b','int',-2,2,'mut int s=x;mut bool flag=b;','s^=i;flag=!flag;','if(flag){return s;}else{return x;}'),
 ('empty','int x','int',3,3,'mut int s=x;','s=1/0;','return s;'),
 ('decreasing','int x','int',MAX,MIN,'mut int s=x;','s=1/0;','return s;'),
 ('maxcount','int x','int',0,32,'mut int s=x;','s+=1;','return s;'),
 ('late','int x,int b','int',0,3,'mut int s=x;','s+=b/(1-i);','s=42;return s;'),
 ('minedge','int x','int',MIN,MIN+1,'mut int s=x;','s=i;','return s;'),
 ('maxedge','int x','int',MAX-1,MAX,'mut int s=x;','s=i;','return s;'),
]
def program(explicit=False,mutation=False):
    funcs=['int twice(int x){return x+x;}']
    for name,args,ret,start,end,prefix,body,tail in SPECS:
        if mutation and name=='add':body='s-=twice(i);'
        if explicit:
            statements=''.join(f'int k{n}={i};'+body.replace('twice(i)',f'twice(k{n})').replace('s^=i;',f's^=k{n};').replace('(1-i)',f'(1-k{n})').replace('s=i;',f's=k{n};') for n,i in enumerate(range(start,end)))
        else:statements=f'for(int i in {start}..{end}){{{body}}}'
        funcs.append(f'{ret} {name}({args}){{{prefix}{statements}{tail}}}')
    funcs.append('int main(){return add(30);}')
    return '\n'.join(funcs)+'\n'
def oracle(name,args,mutation=False):
    try:
        if name=='twice':return a.checked(args[0]*2)
        if name=='add':
            s=args[0]
            for i in range(1,4):s=a.checked(s-2*i if mutation else s+2*i)
            return s
        if name=='signed':
            x,flag=args;s=x
            for i in range(-2,2):s=s^i;flag=not flag
            return s if flag else x
        if name in ('empty','decreasing'):return args[0]
        if name=='maxcount':
            s=args[0]
            for _ in range(32):s=a.checked(s+1)
            return s
        if name=='late':
            s,b=args
            for i in range(3):s=a.checked(s+a.quotient(b,1-i))
            return 42
        if name=='minedge':return MIN
        if name=='maxedge':return MAX-1
        if name=='main':return 18 if mutation else 42
    except a.Trap as exc:return str(exc)
    raise ValueError(name)
def cases():
    ed=EDGES
    sig={'twice':(ed,),'add':(ed,),'signed':(ed,BOOL),'empty':(ed,),'decreasing':(ed,),'maxcount':(ed,),'late':(ed,ed),'minedge':(ed,),'maxedge':(ed,),'main':()}
    return [Case(n,args,oracle(n,args)) for n,ds in sig.items() for args in itertools.product(*ds)]
def representative(rows):
    out=[]
    for n in dict.fromkeys(r.name for r in rows):
        group=[r for r in rows if r.name==n];indices={0,len(group)//2,len(group)-1}
        changed=[i for i,r in enumerate(group) if not a.same(r.result,oracle(r.name,r.args,True))]
        if changed:indices.update((changed[0],changed[-1]))
        for trap in ('overflow','division_by_zero','invalid_shift'):
            i=next((i for i,r in enumerate(group) if r.result==trap),None)
            if i is not None:indices.add(i)
        out.extend(group[i] for i in sorted(indices))
    return out
BAD=[
 'int main(){mut int x=0;for(int i in 0..33){x+=i;}return x;}',
 'int main(){mut int x=0;for(int i in -9223372036854775808..9223372036854775807){x+=i;}return x;}',
 'int main(){mut int x=0;int n=3;for(int i in 0..n){x+=i;}return x;}',
 'int main(){mut int x=0;for(int i in 0..1+2){x+=i;}return x;}',
 'int main(){mut int x=0;for(int i in 0..3){break;}return x;}',
 'int main(){mut int x=0;for(int i in 0..3){continue;}return x;}',
 'int main(){mut int x=0;for(int i in 0..3){return i;}return x;}',
 'int main(){mut int x=0;for(int i in 0..3){int y=i;x+=y;}return x;}',
 'int main(){mut int x=0;for(int i in 0..3){if(i==1){x+=1;}else{x+=2;}}return x;}',
 'int main(){mut int x=0;for(int i in 0..3){i=1;}return x;}',
 'int main(){mut int x=0;for(int i in 0..2){x+=i;}for(int i in 0..2){x+=i;}return x;}',
 'int main(){mut int x=0;for(uint8 i in 0..3){}return x;}',
 'int main(){mut int x=0;int genesis_loop_0_2_0=1;for(int i in 0..3){x+=i;}return x;}',
 'int main(){mut int x=0;for(int i in 0..0){println("bad");}return x;}',
 'int main(){mut int x=0;for(int i in 0..0){int y=42;x=y;}return x;}',
 'bool f(){mut bool x=false;for(int i in 0..0){x=true&&false;}return x;} int main(){return 0;}',
 'int f(){mut int x=0;for(int i in 0..0){x=f();}return x;} int main(){return 0;}',
 'int f(){return 1;} int main(){mut int x=0;for(int i in 0..0){x=f();}return x;}',
 'int main(){mut auto x=0;for(int i in 0..3){x+=i;}return x;}',
 'int main(){mut int x=0;int[1] a=[1];for(int i in 0..3){x+=a[0];}return x;}',
 'int main(){mut int x=0;for(int i in 0..3){x+=i;}if(true){x=42;}else{x=0;}return x;}',
 'int main(){int x=0;for(int i in 0..1){x+=i;}return x;}',
]
def body_bound(n):return 'int main(){mut int x=0;for(int i in 0..1){'+'x+=1;'*n+'}return x;}'
def loop_bound(n):return ''.join(f'int f{i}(){{mut int x=0;for(int i in 0..1){{x+=1;}}return x;}}' for i in range(n))+'int main(){return f0();}'
def checked_invoke(argv, cwd, *, reject=False):
    if not reject:
        return a.invoke(argv, cwd)
    p = subprocess.run([str(x) for x in argv], cwd=cwd, capture_output=True, timeout=180)
    if p.returncode != 1 or p.stdout or not p.stderr.startswith(b'DUR Genesis: '):
        raise AssertionError(f'not a Genesis diagnostic: exit={p.returncode} stdout={p.stdout[:200]!r} stderr={p.stderr[:500]!r}')
    return p.stderr


def qualify(binary,reference,cc,rustc,go,skip_native=False,reference_supports_range=False,allow_sequential_range_joins=False):
    binary=binary.resolve(strict=True);reference=reference.resolve(strict=True)
    counts=collections.Counter();observations={};rows=cases();subset=representative(rows)
    def check(ok,k,d):
        if not ok:raise AssertionError((k,d))
        counts[k]+=1
    with tempfile.TemporaryDirectory(prefix='dur-ir8-range-qa-') as td:
        root=Path(td)
        def typed(*args,exe=binary,reject=False):return checked_invoke([exe,'typed',*args],root,reject=reject)
        old=root/'previous.dur'
        import acceptance28 as prev, acceptance29 as previous, acceptance30 as records, acceptance31 as arrays, acceptance33 as joins
        for source in (prev.TUPLE,previous.NESTED,previous.MONOMORPH,records.NESTED,arrays.NESTED,a.NESTED,joins.NESTED):
            old.write_text(source)
            for args in [('ir',old),('run',old),*[('convert',old,'--to',x) for x in ('c','rust','python','go')]]:
                check(typed(*args)==typed(*args,exe=reference),'old-profile-bytes',args[0])
        old.write_text(program())
        if reference_supports_range:
            check(typed('ir',old)==typed('ir',old,exe=reference),'prior-range-wire','exact canonical prior range')
            for target in ('c','rust','python','go'):
                check(typed('convert',old,'--to',target)==typed('convert',old,'--to',target,exe=reference),'prior-range-export',target)
        else:typed('ir',old,exe=reference,reject=True);check(True,'baseline','prior range refusal')
        def compare(route,name,vals,selected,mutation,collapsed=False):
            def collapse(x):return 'arithmetic_trap' if collapsed and type(x) is str else x
            orig=[collapse(r.result) for r in selected];expect=[collapse(oracle(r.name,r.args,mutation)) for r in selected]
            desired={i for i,(x,y) in enumerate(zip(orig,expect)) if not a.same(x,y)}
            diff={i for i,(x,y) in enumerate(zip(orig,vals)) if not a.same(x,y)}
            wrong={i for i,(x,y) in enumerate(zip(expect,vals)) if not a.same(x,y)}
            check(len(vals)==len(selected) and diff==desired and not wrong,'equivalence',(name,wrong,diff^desired))
            route[name]={'tested':len(vals),'expected_mismatches':len(desired),'mismatches':len(diff),'unexpected':[]}
        for mutation in (False,True):
            wd=root/('mutant' if mutation else 'positive');wd.mkdir()
            src=wd/'source.dur';src.write_text(program(False,mutation));mono=wd/'explicit.dur';mono.write_text(program(True,mutation))
            ir=wd/'source.durir';ir.write_bytes(typed('ir',src));check(ir.read_bytes().startswith(b'DURIR 8 i64-bool-checked\n') and typed('ir',ir)==ir.read_bytes(),'wire','canonical IR8')
            check(a.structural(typed('ir',mono))==a.structural(ir.read_bytes()),'explicit-unroll','independent scalar versions')
            restored=wd/'restored.dur';typed('recover',ir,'--out',restored);check(a.structural(typed('ir',restored))==a.structural(ir.read_bytes()),'recovery','exact IR8 structure')
            route={};values=[[],[],[],[]]
            for row in rows:
                reports=[a.vm(binary,path,row,trace=1024) for path in (src,ir,mono,restored)]
                check(reports[0]==reports[1],'wire-trace',row)
                for i,report in enumerate(reports):
                    values[i].append(a.value(report));check(report['fuel_used']==reports[0]['fuel_used'] and a.trace_before(report)==a.trace_before(reports[0]),'fuel-trace',(row,i))
                if row.name in ('add','main'):
                    s=row.args[0] if row.name=='add' else 30;calls=0
                    for i in range(1,4):
                        calls+=1
                        try:s=a.checked(s-2*i if mutation else s+2*i)
                        except a.Trap:break
                    check(sum(name=='twice' and pc==0 for name,pc,op,fuel in a.trace_before(reports[0]))==calls,'call-once',row)
                check(not reports[0]['trace_truncated'],'trace-complete',row)
            for name,vals in zip(('vm_source','vm_ir','vm_explicit_unroll','vm_recovered'),values):compare(route,name,vals,rows,mutation)
            if not skip_native:
                sys.path.insert(0,str(Path(__file__).resolve().parents[1]));import trinity_ir8 as tr
                original=tr.BOOL_FNS;tr.BOOL_FNS=set()
                try:
                    for target in ['c','rust','python']+(['go'] if go else []):compare(route,'native_'+target,tr.native_results(binary,ir,subset,target,cc,rustc,go),subset,mutation,True)
                finally:tr.BOOL_FNS=original
            observations[wd.name]=route
        bad=root/'bad.dur';dest=root/'bad-output.durir'
        newly_supported={'int main(){mut int x=0;for(int i in 0..2){x+=i;}for(int i in 0..2){x+=i;}return x;}':2,'int main(){mut int x=0;for(int i in 0..3){x+=i;}if(true){x=42;}else{x=0;}return x;}':42}
        for source in BAD:
            if allow_sequential_range_joins and source in newly_supported:
                bad.write_text(source);check(a.value(a.vm(binary,bad,Case('main',(),newly_supported[source])))==newly_supported[source],'newly-supported',source)
                continue
            bad.write_text(source);typed('ir',bad,'--out',dest,reject=True);check(not dest.exists() and bad.read_text()==source,'refusal',source)
        for gen,limits,want in [(body_bound,(16,17),16),(loop_bound,(8,9),1)]:
            for i,n in enumerate(limits):
                bad.write_text(gen(n))
                if i==0:check(a.value(a.vm(binary,bad,Case('main',(),want)))==want,'bound',(gen.__name__,n))
                else:typed('ir',bad,'--out',dest,reject=True);check(not dest.exists(),'bound',(gen.__name__,n))
        for source,want in [
            ('int main(){mut int x=0;for(int i in 0..3){x+=1/(1-i);}x=42;return x;}','division_by_zero'),
            ('int main(){mut int x=9223372036854775806;for(int i in 0..2){x+=1;}x=42;return x;}','overflow'),
            ('int main(){mut int x=42;for(int i in 3..3){x=1/0;}return x;}',42),
            ('int main(){mut int x=42;for(int i in 5..2){x=1/0;}return x;}',42),
            ('int main(){for(int i in 0..2){}return 42;}',42),
        ]:
            bad.write_text(source);check(a.value(a.vm(binary,bad,Case('main',(),want)))==want,'order-counterexample',want)
    return {'binary_sha256':a.sha(binary.read_bytes()),'reference_sha256':a.sha(reference.read_bytes()),'counts':dict(counts),'vectors':len(rows),'reexport_vectors':len(subset),'observations':observations,'proof':False}
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--dur',type=Path,required=True);p.add_argument('--reference',type=Path,required=True);p.add_argument('--cc',default='cc');p.add_argument('--rustc',default='rustc');p.add_argument('--go');p.add_argument('--skip-native',action='store_true');p.add_argument('--reference-supports-range',action='store_true');p.add_argument('--report',type=Path);p.add_argument('--allow-sequential-range-joins',action='store_true')
    args=p.parse_args();result=qualify(args.dur,args.reference,args.cc,args.rustc,args.go,args.skip_native,args.reference_supports_range,args.allow_sequential_range_joins);text=json.dumps(result,sort_keys=True,indent=2)+'\n'
    if args.report:
        with args.report.open('x') as file:file.write(text)
    print(text,end='')
