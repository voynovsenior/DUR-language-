#!/usr/bin/env python3
"""Independent finite Phase38 verification: consecutive joins and Go mutation."""
import argparse, itertools, json, tempfile, sys, os
from pathlib import Path
import acceptance32 as a
import acceptance34_rust as r
import acceptance24 as goqa
from acceptance34 import checked_invoke
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import trinity_ir8 as tr
CASE=a.Case
def oracle(name,args,mut=False):
    if name=='main': return oracle('three',(10,True,True,True),mut)
    x,*flags=args
    try:
        for i,b in enumerate(flags):
            if i==0: x=a.checked(x+(10 if b else -2))
            elif i==1: x=a.checked(x*(2 if b else -1))
            else: x=a.checked(x+(-2 if mut else 2) if b else x-4)
        return x
    except a.Trap as e:return str(e)

def program(mut=False, two=False):
    head='bool cond(bool b){return b;} int done(int x){return x;}'
    f='mut int x=v;if(cond(a)){x+=10;}else{x-=2;}if(cond(b)){x*=2;}else{x=-x;}'
    if two:return head+'int two(int v,bool a,bool b){'+f+'return done(x);}int main(){return two(10,true,true);}'
    return head+'int three(int v,bool a,bool b,bool c){'+f+'if(cond(c)){x'+('-=' if mut else '+=')+'2;}else{x-=4;}return done(x);}int main(){return three(10,true,true,true);}'
def go_calc(op,x,y):
    if op=='andnot':return x & ~y
    return r.calc(op,x,y)
def go_source(rows,mut=False):
    symbols={**a.OPS,'andnot':'&^'}
    return 'package main\n'+''.join(f'func {v.name}() int64 {{var x int64={v.x};var y int64={v.y};x {symbols[v.mutant_op if mut else v.op]}=y;return x}}\n' for v in rows)+'func main() int64{return 0}\n'
def qualify(binary,reference,rustc,go,cc,reference_supports_phase38=False):
    binary=binary.resolve(strict=True);reference=reference.resolve(strict=True)
    stats={}
    def compare(key,values,original,expected):
        assert len(values)==len(expected)==len(original),(key,len(values),len(expected))
        wrong=[i for i,(v,e) in enumerate(zip(values,expected)) if not a.same(v,e)]
        assert not wrong,(key,wrong[:10])
        stats[key]={'tested':len(values),'mismatches':sum(not a.same(x,y) for x,y in zip(values,original)),'unexpected':0}
    with tempfile.TemporaryDirectory(prefix='dur-phase38-independent-') as d:
        wd=Path(d)
        def typed(*args,exe=binary,reject=False):return checked_invoke([exe,'typed',*args],wd,reject=reject)
        rows=[CASE(n,(v,*flags),oracle(n,(v,*flags))) for n,k in [('three',3)] for v in a.EDGES for flags in itertools.product((False,True),repeat=k)]+[CASE('main',(),42)]
        subset=[x for x in rows if x.args==() or x.args[0] in (a.MIN,0,10,a.MAX)]
        for mut in (False,True):
            s=wd/'joins.dur';s.write_text(program(mut));ir=wd/'joins.durir';ir.write_bytes(typed('ir',s));assert typed('ir',ir)==ir.read_bytes()
            if reference_supports_phase38:assert typed('ir',s,exe=reference)==ir.read_bytes()
            else:typed('ir',s,exe=reference,reject=True)
            out=wd/'join-recovered.dur';typed('recover',ir,'--out',out);assert a.structural(typed('ir',out))==a.structural(ir.read_bytes())
            expected=[oracle(x.name,x.args,mut) for x in rows]; original=[x.result for x in rows]
            reference_traces=None
            for label,p in [('source',s),('wire',ir),('recovered',out)]:
                reports=[a.vm(binary,p,row,trace=4096) for row in rows]
                compare(f'joins-{mut}-{label}',[a.value(x) for x in reports],original,expected)
                traces=[(v['fuel_used'],a.trace_before(v)) for v in reports]
                if reference_traces is None:reference_traces=traces
                else: assert traces==reference_traces
                for row,rep,e in zip(rows,reports,expected):
                    assert not rep['trace_truncated']
                    if type(e) is int:
                        trace=a.trace_before(rep);assert sum(n=='cond' and pc==0 for n,pc,_,_ in trace)==(2 if row.name=='two' else 3)
                        assert sum(n=='done' and pc==0 for n,pc,_,_ in trace)==1
            old=tr.BOOL_FNS;tr.BOOL_FNS=set()
            try:
                for t in ('c','rust','go','python'):
                    collapse=lambda x:'arithmetic_trap' if type(x) is str else x
                    compare(f'joins-{mut}-native-{t}',tr.native_results(binary,ir,subset,t,cc,rustc,go),[collapse(x.result) for x in subset],[collapse(oracle(x.name,x.args,mut)) for x in subset])
            finally:tr.BOOL_FNS=old
            out.unlink()
        s=wd/'two.dur';s.write_text(program(two=True));ir=wd/'two.durir';ir.write_bytes(typed('ir',s));out=wd/'two-recovered.dur';typed('recover',ir,'--out',out)
        assert a.structural(typed('ir',out))==a.structural(ir.read_bytes())
        if reference_supports_phase38:assert typed('ir',s,exe=reference)==ir.read_bytes()
        else:typed('ir',s,exe=reference,reject=True)
        two_rows=[CASE('two',(v,b,c),oracle('two',(v,b,c))) for v,b,c in itertools.product(a.EDGES,(False,True),(False,True))]
        for label,p in [('source',s),('wire',ir),('recovered',out)]:
            compare('two-False-'+label,[a.value(a.vm(binary,p,row)) for row in two_rows],[r.result for r in two_rows],[r.result for r in two_rows])
        local,bad=r.corpus()
        for x,y in itertools.product(r.EDGES,repeat=2):
            local.append(r.l.LocalCase('f'+str(len(local)),x,y,'andnot',x&~y,'xor',x^y))
        from acceptance29_locals import representative
        sub=representative(local)
        for mut in (False,True):
            batches=[local[i:i+100] for i in range(0,len(local),100)]
            for i,batch in enumerate(batches):
                host=wd/f'go{mut}-{i}';host.mkdir()
                p=host/'original.go';txt=go_source(batch,mut);p.write_text(txt)
                if not reference_supports_phase38:typed('import-source',p,'--from','go',exe=reference,reject=True)
                src=host/'source.dur';src.write_bytes(typed('import-source',p,'--from','go'));ir=host/'wire.durir';ir.write_bytes(typed('ir',src));assert typed('ir',ir)==ir.read_bytes()
                if reference_supports_phase38:assert typed('import-source',p,'--from','go',exe=reference)==src.read_bytes() and typed('ir',src,exe=reference)==ir.read_bytes()
                out=host/'restored.dur';typed('recover',ir,'--out',out);assert a.structural(typed('ir',out))==a.structural(ir.read_bytes())
                original=[x.result for x in batch];expected=[x.mutant_result if mut else x.result for x in batch]
                native_rows=[(x.name,(),v) for x,v in zip(batch,expected)]+[('main',(),0)]
                native_src=host/'native.go';native_src.write_text(goqa.native_source(txt,'go',native_rows));exe=host/'native-run'
                env=os.environ.copy()
                for k in ('GOOS','GOARCH','GOEXPERIMENT'):env.pop(k,None)
                env.update(GOTOOLCHAIN='local',GOENV='off',GOFLAGS='',GO111MODULE='off',GOWORK='off',GOPROXY='off',GOSUMDB='off',CGO_ENABLED='0',GOCACHE=str(wd/'gocache'),GOPATH=str(wd/'gopath'))
                goqa.invoke([go,'build','-o',exe,native_src],host,env=env)
                native=[int(v) for v in goqa.invoke([exe],host,env=env).decode('ascii').splitlines()]
                assert native[-1]==0;compare(f'go-{mut}-{i}-original',native[:-1],original,expected)
                selected=[CASE(x.name,(),v) for x,v in zip(batch,expected)]
                for label,file in [('source',src),('wire',ir),('recovered',out)]:
                    compare(f'go-{mut}-{i}-{label}',[a.value(a.vm(binary,file,row)) for row in selected],original,expected)
            host=wd/f'go-export-{mut}';host.mkdir();p=host/'origin.go';p.write_text(go_source(sub,mut));src=host/'source.dur';src.write_bytes(typed('import-source',p,'--from','go'));ir=host/'wire.durir';ir.write_bytes(typed('ir',src))
            expect=[x.mutant_result if mut else x.result for x in sub];orig=[x.result for x in sub]
            for t in ('c','rust','python','go'):
                compare(f'go-{mut}-export-{t}',tr.native_results(binary,ir,[CASE(x.name,(),v) for x,v in zip(sub,expect)],t,cc,rustc,go),orig,expect)
        dynamic='''package main
func bits(a int64,b int64) int64 {var x int64=a;var old int64=x;x ^= b;x &^= 7;x |= 2;return x ^ old}
func reset(a int64) int64 {var x int64=a;x ^= 1;var old int64=x;x=20;x+=22;return x ^ old}
func main() int64 {return reset(1)}
'''
        host=wd/'dynamic';host.mkdir();p=host/'original.go';p.write_text(dynamic);src=host/'source.dur';src.write_bytes(typed('import-source',p,'--from','go'));ir=host/'wire.durir';ir.write_bytes(typed('ir',src));out=host/'restored.dur';typed('recover',ir,'--out',out);assert a.structural(typed('ir',out))==a.structural(ir.read_bytes())
        dynrows=[CASE('bits',(x,y),(((x^y)&~7)|2)^x) for x,y in itertools.product(a.EDGES,repeat=2)]+[CASE('reset',(x,),42^(x^1)) for x in a.EDGES]+[CASE('main',(),42)]
        exp=[x.result for x in dynrows]
        compare('dynamic-original',goqa.native_observations(host,dynamic,'go',[(x.name,x.args,x.result) for x in dynrows],go),exp,exp)
        for label,file in [('source',src),('wire',ir),('recovered',out)]:
            compare('dynamic-'+label,[a.value(a.vm(binary,file,row)) for row in dynrows],exp,exp)
        rejected=0
        for x,y,op,_ in bad:
            v=r.l.LocalCase('f',x,y,op,0,op,0);p=wd/'bad.go';p.write_text(go_source([v]));dest=wd/'bad.dur';typed('import-source',p,'--from','go','--out',dest,reject=True);assert not dest.exists();rejected+=1
        for text in ['func f(a int64) int64{var x int64=a;x+=1;return x}','func f(a int64) int64{var x int64=42;x=a;x*=2;return x}','func f(a int64) int64{a=42;return a}','func f() int64{var x int64=1;for x<2{x+=1};return x}','func f() int64{var x int64=1;if true{x=42};return x}']:
            p=wd/'bad.go';p.write_text('package main\n'+text+'\nfunc main() int64{return 0}\n');typed('import-source',p,'--from','go','--out',dest,reject=True);assert not dest.exists();rejected+=1
        for text in ['int main(){mut int x=0;'+('if(true){x+=1;}else{x-=1;}'*4)+'return x;}','int main(){mut int x=1;if(true){if(true){x=2;}else{x=3;}}else{x=4;}return x;}']:
            p=wd/'bad-join.dur';p.write_text(text);typed('ir',p,'--out',dest,reject=True);assert not dest.exists();rejected+=1
    return {'binary_sha256':a.sha(binary.read_bytes()),'reference_sha256':a.sha(reference.read_bytes()),'observations':stats,'refusals':rejected,'proof':False}
if __name__=='__main__':
    p=argparse.ArgumentParser()
    for flag in ('dur','reference','report'):p.add_argument('--'+flag,type=Path,required=True)
    for flag in ('rustc','go'):p.add_argument('--'+flag,required=True)
    p.add_argument('--cc',default='cc');p.add_argument('--reference-supports-phase38',action='store_true');x=p.parse_args()
    res=qualify(x.dur,x.reference,x.rustc,x.go,x.cc,x.reference_supports_phase38);x.report.write_text(json.dumps(res,indent=2)+'\n')
