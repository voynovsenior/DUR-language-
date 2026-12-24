#!/usr/bin/env python3
"""Independent logical active scalar slot oracle and CLI acceptance."""
import argparse,functools,json,itertools,re,tempfile
from pathlib import Path
import acceptance32 as a
from acceptance34 import checked_invoke
PUSH={'arg','const','bool','local'}
BINARY={'add','sub','mul','div','rem','bitand','bitor','bitxor','and','or','xor','shl','shr','eq','ne','lt','le','gt','ge'}
UNARY={'neg','not','bitnot'}
def parse(raw):
    assert raw.splitlines()[0]==b'DURIR 8 i64-bool-checked'
    functions=[]
    for line in raw.decode().splitlines()[1:]:
        words=line.split()
        if words[0]=='fn':functions.append((words[1],len(words[5:]),[]))
        elif words[0]=='end':continue
        else:functions[-1][2].append((words[0],int(words[1]) if len(words)>1 and words[1].lstrip('-').isdigit() else None))
    return functions
def static_path_peak(functions,entry):
    """Enumerate both forward terminal paths, recursively accounting for live ancestor slots."""
    @functools.lru_cache(None)
    def visit(i,pc,stack,locals_):
        name,arity,ops=functions[i]
        op,operand=ops[pc];before=arity+stack+locals_
        if op=='ret':return before
        if op=='brfalse':
            assert stack==1
            return max(before,visit(i,pc+1,0,locals_),visit(i,operand,0,locals_))
        child=0
        if op in PUSH:stack+=1
        elif op in BINARY:assert stack>=2;stack-=1
        elif op in UNARY:assert stack>=1
        elif op=='bind':assert stack>=1;stack-=1;locals_+=1
        elif op=='call':
            argc=functions[operand][1];assert stack>=argc
            stack-=argc;child=arity+locals_+stack+visit(operand,0,0,0);stack+=1
        else:raise ValueError((name,pc,op))
        return max(before,child,visit(i,pc+1,stack,locals_))
    return visit(next(i for i,f in enumerate(functions) if f[0]==entry),0,0,0)
def trace_peak(functions,trace):
    """Reconstruct suspended parent residual stack, arguments and locals from full VM trace."""
    count={name:n for name,n,_ in functions};frames={};peak=0
    for e in trace:
        d=e['depth'];base=count[e['function']]+len(e['stack'])+len(e['locals']);ancestor=0
        for parent_depth in range(1,d):
            pe=frames[parent_depth]
            assert pe['phase']=='before'
            call=re.fullmatch(r'Call\((\d+)\)',pe['op']);assert call
            argc=functions[int(call[1])][1]
            residual=len(pe['stack'])-argc;assert residual>=0
            ancestor+=count[pe['function']]+len(pe['locals'])+residual
        peak=max(peak,base+ancestor)
        frames[d]=e
        for expired in [j for j in frames if j>d]:del frames[expired]
    return peak
CASES=[
 ('residual','int zero(){return 2;}int leaf(int a,int b){int x=a+b;int y=x+1;return x+y;}int mid(int a){int saved=a+1;return 3+leaf(saved,zero());}int main(){return 10+mid(12);}',[('main',(),44),('zero',(),2),('leaf',(1,2),7),('mid',(12,),34)]),
 ('nested','int inner(int x){return x+1;}int leaf(int a,int b){int saved=a+b;return saved+inner(b);}int outer(int a){int saved=a+1;return saved+leaf(saved,2);}int main(){return outer(12);}',[('main',(),31),('outer',(12,),31),('leaf',(7,2),12)]),
 ('branch','int heavy(int x){int a=x+1;int b=a+2;return a+b;}int choose(bool b,int x){if(b){return x;}else{return heavy(x)+10;}}int main(){return choose(true,42);}',[('main',(),42),('choose',(True,42),42),('choose',(False,0),14),('choose',(False,a.MAX),'overflow')]),
 ('trap','int first(int x){return x+1;}int g(int x,int y){int v=x+2;return v+first(x)/y;}int main(){return g(2,1);}',[('main',(),7),('g',(2,0),'division_by_zero'),('g',(a.MAX,1),'overflow')]),
 ('args','int unused(int a,int b,int c,int d){return a+b+c+d;}bool eqb(bool a,bool b){return a==b;}int main(){return 42;}',[('main',(),42),('eqb',(True,False),False),('unused',(1,2,3,4),10)]),
 ('join','int pick(bool b,int x){mut int y=x;if(b){y+=1;}else{y-=1;}return y+2;}int main(){return pick(true,39);}',[('main',(),42),('pick',(False,39),40)]),
]
def qualify(binary,reference):
    binary=binary.resolve(strict=True);reference=reference.resolve(strict=True)
    stats={};counts={}
    def count(k):counts[k]=counts.get(k,0)+1
    def invoke(base,args,exe=binary,reject=False):return checked_invoke([exe,'typed',*base,*args],root,reject=reject)
    with tempfile.TemporaryDirectory(prefix='dur-phase44-slots-qa-') as td:
        root=Path(td)
        for label,text,entries in CASES:
            p=root/f'{label}.dur';p.write_text(text);wire=invoke(('ir',p),());assert wire==invoke(('ir',p),(),exe=reference);count('old-wire')
            ir=root/f'{label}.durir';ir.write_bytes(wire);functions=parse(wire)
            for entry,args,want in entries:
                flags=['--function',entry]
                for n in args:flags+=['--arg',str(n).lower()]
                sh=invoke(('shield',p),['--function',entry]);assert sh==invoke(('shield',p),['--function',entry],exe=reference);count('old-shield')
                # First obtain conservative bound at a high budget; then validate independently by path enumeration.
                report=json.loads(invoke(('shield',p),['--function',entry,'--slot-budget','65536']))
                bound=report['max_live_scalar_slots'];expected=static_path_peak(functions,entry)
                assert bound>=expected,(label,entry,bound,expected)
                if bound==expected:count('exact-static-path')
                else:count('conservative-static-path')
                assert json.loads(sh)=={k:v for k,v in report.items() if k not in ('slot_budget','max_live_scalar_slots')}
                assert json.loads(invoke(('shield',ir),['--function',entry,'--slot-budget',str(bound)]))['max_live_scalar_slots']==bound
                for path in (p,ir):
                    before=path.read_bytes()
                    for base,params in [(('shield',path),['--function',entry]),(('run',path),flags)]:
                        for cap in (0,bound-1):
                            error=invoke(base,params+['--slot-budget',str(cap)],reject=True);assert b'static live scalar slot bound' in error;count('under-budget-refusal')
                            dest=root/'refused.json';invoke(base,params+['--slot-budget',str(cap),'--out',dest],reject=True);assert not dest.exists();count('no-output-on-refusal')
                    assert path.read_bytes()==before
                    for fuel in (0,1,2,3,7,17,100):
                        opts=flags+['--fuel',str(fuel)]
                        original=invoke(('run',path),opts)
                        assert original==invoke(('run',path),opts,exe=reference);count('old-run')
                        trace=json.loads(invoke(('run',path),opts+['--trace','4096']))
                        assert not trace['trace_truncated'];runtime=trace_peak(functions,trace['trace'])
                        actual=json.loads(invoke(('run',path),opts+['--slot-budget',str(bound)]))
                        assert actual['static_live_scalar_slots']==bound and actual['peak_live_scalar_slots']==runtime and runtime<=bound,(label,entry,fuel,runtime,actual)
                        assert json.loads(original)=={k:v for k,v in actual.items() if k not in ('slot_budget','static_live_scalar_slots','peak_live_scalar_slots')}
                        if fuel==100:assert a.same(a.value(actual),want),(label,entry,a.value(actual),want)
                        count('runtime-trace-exact')
                    dest=root/'refused.json';invoke(('run',path),flags+['--slot-budget',str(bound),'--trace','1','--out',dest],reject=True);assert not dest.exists()
                    error=invoke(('run',path),flags+['--slot-budget',str(bound),'--trace','1'],reject=True);assert b'excludes trace' in error;count('trace-refusal')
                stats[label+':'+entry+':'+str(args)]={'static_bound':bound,'independent_path_peak':expected}
            # Prior wire errors for bad arguments should stay equally refused even with high budget.
            for op in ('run','shield'):
                invoke((op,p),['--function','missing','--slot-budget','65536'],reject=True);count('unknown-entry-refusal')
    return {'binary_sha256':a.sha(binary.read_bytes()),'reference_sha256':a.sha(reference.read_bytes()),'scope':'logical live scalar slots, not bytes or RSS','stats':stats,'counts':counts,'proof':False}
if __name__=='__main__':
    p=argparse.ArgumentParser()
    for flag in ('dur','reference','report'):p.add_argument('--'+flag,type=Path,required=True)
    x=p.parse_args();res=qualify(x.dur,x.reference);x.report.write_text(json.dumps(res,indent=2)+'\n')
