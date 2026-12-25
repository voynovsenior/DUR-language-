"""Independent CIB8 metered graph trace: complete typed snapshots and reverse replay."""
import itertools,os,struct,subprocess,sys,tempfile
from pathlib import Path
from typed_entry_oracle import oracle,encode,args_wire
from typed_graph_oracle import bundle
from typed_graph_meter_oracle import model as meter_model

def cells(values):
    return '['+','.join(f'{2 if isinstance(v,bool) else 1}:{int(v)}' for v in values)+']'
def execution(data,args):
    ops=[];pos=5
    for _ in range(data[4]):
        op=data[pos];pos+=1;arg=0
        if op==1:arg=struct.unpack_from('<q',data,pos)[0];pos+=8
        elif op in (5,12,13,14,15,21,22):arg=data[pos];pos+=1
        ops.append((op,arg))
    assert pos==len(data)
    stack=[];local=[];steps=[];pc=0
    f={2:lambda a,b:a+b,3:lambda a,b:a-b,4:lambda a,b:a*b,6:lambda a,b:a==b,7:lambda a,b:a!=b,8:lambda a,b:a<b,9:lambda a,b:a<=b,10:lambda a,b:a>b,11:lambda a,b:a>=b}
    while True:
        op,arg=ops[pc];steps.append((pc,op,arg,cells(stack),cells(local)))
        if op in (21,22):local.append(args[arg])
        elif op in (13,14):local.append(stack.pop())
        elif op==1:stack.append(arg)
        elif op==5:stack.append(bool(arg))
        elif op==12:stack.append(local[arg])
        elif op==16:
            if not stack.pop():pc=ops.index((17,0))+1;continue
        elif op==17:pc=ops.index((18,0))+1;continue
        elif op==18:pass
        elif op==15:
            v=stack[0]
            return steps,('RESULT I64 '+str(v)) if arg==1 else ('RESULT BOOL '+str(v).lower()),v
        elif op in (19,20):
            v=stack.pop();v=-v if op==19 else not v
            if op==19 and not -2**63<=v<2**63:return steps,f'TRAP overflow {pc}',None
            stack.append(v)
        else:
            b,a=stack.pop(),stack.pop();v=f[op](a,b)
            if op<=4 and not -2**63<=v<2**63:return steps,f'TRAP overflow {pc}',None
            stack.append(v)
        pc+=1
def model(stages,helpers,arguments,budget):
    state=list(arguments);used=0;events=[];num_results=0
    for i,(target,kind,slots) in enumerate(stages):
        steps,terminal,v=execution(helpers[target],tuple(state[j] for j in slots))
        charged=min(budget-used,len(steps))
        for pc,op,arg,stack,locals_ in steps[:charged]:
            used+=1
            events.append(f'EVENT {used} STAGE {i} TARGET {target} PC {pc} OP {op} ARG {arg} STACK {stack} LOCALS {locals_} GRAPH {cells(state)}')
        if charged<len(steps):
            terminal=f'STAGE {i} FUEL exhausted {steps[charged][0]} FUEL {used}';break
        if v is None:
            terminal=f'STAGE {i} {terminal} FUEL {used}';break
        state.append(v);num_results+=1
        events.append(f'STAGE_RESULT {i} FUEL {used} GRAPH {cells(state)}')
    else:terminal=f'{terminal} FUEL {used}'
    text='\n'.join(['CIB8-TRACE-v1','FORWARD',*events,'TERMINAL '+terminal,'BACKWARD',*reversed(events),''])
    assert terminal==meter_model(stages,helpers,arguments,budget)
    return text,terminal,used,num_results
def main(trace,meter):
    trace,meter=Path(trace).resolve(),Path(meter).resolve()
    env=dict(os.environ);env.pop("DUR_STORAGE_ROOT",None)
    def call(p,e):
        r=subprocess.run([p],capture_output=True,check=True,env=e,timeout=10)
        assert not r.stderr,r.stderr
        return r.stdout
    for p in (trace,meter):assert call(p,env)==b'-1\n'
    values=(-2**63,-2,-1,0,1,2,2**63-1)
    profiles=[
        ([1],[(0,1,[0]),(1,1,[1]),(2,1,[2])],
         [b'pure int main(int a){return -a;}',b'pure int main(int a){return a+1;}',b'pure int main(int a){return a*2;}']),
        ([1,2],[(0,1,[0,1]),(1,2,[2]),(2,1,[3,0])],
         [b'pure int main(int a,bool b){if(b){return -a;}else{return a;}}',b'pure bool main(int a){return a<0;}',b'pure int main(bool a,int b){if(a){return b-1;}else{return b+1;}}']),
        ([1,2],[(2,1,[0,1]),(0,1,[2]),(1,1,[0,3])],
         [b'pure int main(int a){int x=a+1;return x;}',b'pure int main(int a,int b){return a*b;}',b'pure int main(int a,bool b){if(b){return a;}else{return -a;}}']),
        ([2],[(0,2,[0]),(2,2,[1]),(1,2,[0,2])],
         [b'pure bool main(bool a){return !a;}',b'pure bool main(bool a,bool b){return a==b;}',b'pure bool main(bool a){return !!a;}'])]
    def defaultargs(s):
        sig=s.split(b'main(',1)[1].split(b')',1)[0].split(b',')
        return tuple(False if a.startswith(b'bool ') else 0 for a in sig if a)
    totals={"exhausted":0,"overflow":0,"result":0}
    total_events=0;result_events=0
    with tempfile.TemporaryDirectory() as td:
        env['DUR_STORAGE_ROOT']=td;root=Path(td)
        program,args,fuel=[root/x for x in ('program.cib8','args.cia8','fuel.cif8')]
        for p in (trace,meter):assert call(p,env)==b'-2\n'
        program.write_bytes(b'')
        for p in (trace,meter):assert call(p,env)==b'-3\n'
        args.write_bytes(b'')
        for p in (trace,meter):assert call(p,env)==b'-4\n'
        def check(p):
            files=[(f,f.read_bytes()) for f in (program,args,fuel) if f.exists()]
            result=call(p,env);assert all(f.read_bytes()==v for f,v in files)
            assert result.endswith(b'\n0\n'),result
            return result
        for kinds,stages,sources in profiles:
            helpers=[encode(oracle(s,defaultargs(s))) for s in sources]
            raw=bundle(kinds,stages[-1][1],stages,helpers);program.write_bytes(raw)
            for v in itertools.product(*(values if k==1 else (False,True) for k in kinds)):
                args.write_bytes(b'CIA8'+args_wire(v)[4:])
                _,_,spent,_=model(stages,helpers,v,240)
                for budget in set(range(spent+2))|{240}:
                    fuel.write_bytes(b'CIF8'+struct.pack('<H',budget))
                    expected,term,n,r=model(stages,helpers,v,budget)
                    actual=check(trace);assert actual==(expected+'\n0\n').encode(),(v,budget,expected,actual)
                    assert check(meter)==(term+'\n0\n').encode()
                    totals['exhausted' if 'exhausted' in term else 'overflow' if 'overflow' in term else 'result']+=1
                    total_events+=n;result_events+=r
        malformed={b'CIF8':'ERR budget length',b'CIF8\x00\x00\x00':'ERR budget length',b'CIF7\x00\x00':'ERR budget magic',b'CIF8\xf1\x00':'ERR budget range',b'CIF8\xff\xff':'ERR budget range'}
        for data,e in malformed.items():
            fuel.write_bytes(data);assert check(trace)==check(meter)==(e+'\n0\n').encode()
        fuel.write_bytes(b'CIF8\x00\x00')
        old=program.read_bytes();program.write_bytes(b'CIB7'+old[4:]);assert check(trace)==check(meter)==b'ERR graph magic\n0\n'
        program.write_bytes(old);args.write_bytes(b'CIA7'+args.read_bytes()[4:]);assert check(trace)==check(meter)==b'ERR args magic\n0\n'
        print(f'{totals}; {total_events} charged instruction snapshots and {result_events} stage-result snapshots per direction; 7 paired invalid-input refusals; 8 scope/input checks')
if __name__=='__main__':main(*sys.argv[1:])
