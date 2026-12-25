"""Independent Python CIB5 operational meter and prefix-cut CIB8 fuel oracle."""
import itertools,os,struct,subprocess,sys,tempfile
from pathlib import Path
from typed_entry_oracle import oracle,encode,args_wire
from typed_compose_oracle import value
from typed_graph_oracle import bundle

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
        op,arg=ops[pc];steps.append(pc)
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
    state=list(arguments);used=0
    for i,(target,kind,slots) in enumerate(stages):
        steps,terminal,v=execution(helpers[target],tuple(state[j] for j in slots))
        if budget-used<len(steps):
            return f'STAGE {i} FUEL exhausted {steps[budget-used]} FUEL {budget}'
        used+=len(steps)
        if v is None:return f'STAGE {i} {terminal} FUEL {used}'
        state.append(v)
    return f'{terminal} FUEL {used}'
def main(meter,plain):
    meter,plain=Path(meter).resolve(),Path(plain).resolve()
    env=dict(os.environ);env.pop("DUR_STORAGE_ROOT",None)
    def call(p,e):
        r=subprocess.run([p],capture_output=True,check=True,env=e,timeout=10)
        assert not r.stderr,r.stderr
        return r.stdout
    for p in (meter,plain):assert call(p,env)==b'-1\n'
    values=(-2**63,-2,-1,0,1,2,2**63-1)
    profiles=[
        ([1],[(0,1,[0]),(1,1,[1]),(2,1,[2])],
         [b'pure int main(int a){return -a;}',b'pure int main(int a){return a+1;}',b'pure int main(int a){return a*2;}']),
        ([1,2],[(0,1,[0,1]),(1,2,[2]),(2,1,[3,0])],
         [b'pure int main(int a,bool b){if(b){return -a;}else{return a;}}',b'pure bool main(int a){return a<0;}',b'pure int main(bool a,int b){if(a){return b-1;}else{return b+1;}}']),
        ([1,2],[(2,1,[0,1]),(0,1,[2]),(1,1,[0,3])],
         [b'pure int main(int a){return a+1;}',b'pure int main(int a,int b){return a*b;}',b'pure int main(int a,bool b){if(b){return a;}else{return -a;}}']),
        ([2],[(0,2,[0]),(2,2,[1]),(1,2,[0,2])],
         [b'pure bool main(bool a){return !a;}',b'pure bool main(bool a,bool b){return a==b;}',b'pure bool main(bool a){return !!a;}'])]
    def defaultargs(s):
        sig=s.split(b'main(',1)[1].split(b')',1)[0].split(b',')
        return tuple(False if a.startswith(b'bool ') else 0 for a in sig if a)
    totals={"exhausted":0,"overflow":0,"result":0};plain_count=0
    with tempfile.TemporaryDirectory() as td:
        env['DUR_STORAGE_ROOT']=td;root=Path(td)
        program,args,fuel=[root/x for x in ('program.cib8','args.cia8','fuel.cif8')]
        for p in (meter,plain):assert call(p,env)==b'-2\n'
        program.write_bytes(b'')
        for p in (meter,plain):assert call(p,env)==b'-3\n'
        args.write_bytes(b'');assert call(meter,env)==b'-4\n'
        def check(p):
            files=[(f,f.read_bytes()) for f in (program,args,fuel) if f.exists()]
            result=call(p,env);assert all(f.read_bytes()==v for f,v in files)
            assert result.endswith(b'\n0\n'),result
            return result[:-3].decode()
        for kinds,stages,sources in profiles:
            helpers=[encode(oracle(s,defaultargs(s))) for s in sources]
            raw=bundle(kinds,stages[-1][1],stages,helpers);program.write_bytes(raw)
            for v in itertools.product(*(values if k==1 else (False,True) for k in kinds)):
                args.write_bytes(b'CIA8'+args_wire(v)[4:])
                full=model(stages,helpers,v,240)
                clean=full.rsplit(' FUEL ',1)[0];assert check(plain)==clean
                plain_count+=1
                spent=int(full.rsplit(' ',1)[-1])
                for budget in set(range(spent+2))|{240}:
                    fuel.write_bytes(b'CIF8'+struct.pack('<H',budget))
                    expected=model(stages,helpers,v,budget);actual=check(meter)
                    assert actual==expected,(v,budget,expected,actual)
                    totals['exhausted' if 'exhausted' in expected else 'overflow' if 'overflow' in expected else 'result']+=1
        malformed={b'CIF8':'ERR budget length',b'CIF8\x00\x00\x00':'ERR budget length',b'CIF7\x00\x00':'ERR budget magic',b'CIF8\xf1\x00':'ERR budget range',b'CIF8\xff\xff':'ERR budget range'}
        for data,e in malformed.items():
            fuel.write_bytes(data);assert check(meter)==e
        # Program/argument validation cannot be masked by a zero budget.
        fuel.write_bytes(b'CIF8\x00\x00')
        old=program.read_bytes();program.write_bytes(b'CIB7'+old[4:]);assert check(meter)=='ERR graph magic'
        program.write_bytes(old);args.write_bytes(b'CIA7'+args.read_bytes()[4:]);assert check(meter)=='ERR args magic'
        print(f'{totals}; {plain_count} unmetered exact terminal comparisons; 5 malformed budget refusals; 2 validation priority checks; 7 scope/input checks')
if __name__=='__main__':main(*sys.argv[1:])
