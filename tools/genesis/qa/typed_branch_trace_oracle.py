"""Independent CIB3 step model; verify complete snapshots in both directions."""
import itertools, os, random, struct, subprocess, sys, tempfile
from pathlib import Path
from typed_branch_oracle import oracle
from typed_branch_wire_oracle import wire

def model(data):
    pos=5;ops=[]
    for _ in range(data[4]):
        op=data[pos];pos+=1;arg=0
        if op==1:arg=struct.unpack_from('<q',data,pos)[0];pos+=8
        elif op in (5,12,13,14):arg=data[pos];pos+=1
        ops.append((op,arg))
    assert pos==len(data)
    stack=[];locals_=[];events=[];pc=0
    def cells(xs):return '['+','.join(f'{kind}:{value}' for kind,value in xs)+']'
    funcs={2:lambda a,b:a+b,3:lambda a,b:a-b,4:lambda a,b:a*b,
           6:lambda a,b:a==b,7:lambda a,b:a!=b,8:lambda a,b:a<b,
           9:lambda a,b:a<=b,10:lambda a,b:a>b,11:lambda a,b:a>=b}
    while True:
        op,arg=ops[pc]
        events.append(f'EVENT {len(events)} PC {pc} OP {op} ARG {arg} STACK {cells(stack)} LOCALS {cells(locals_)}')
        if op in (1,5):stack.append((1 if op==1 else 2,arg))
        elif op==12:stack.append(locals_[arg])
        elif op in (13,14):locals_.append(stack.pop())
        elif op==16:
            if not stack.pop()[1]:
                pc=ops.index((17,0))+1
                continue
        elif op==17:
            pc=ops.index((18,0))+1
            continue
        elif op==18:pass
        elif op==15:
            typ,val=stack[0]
            terminal=f'RESULT I64 {val}' if typ==1 else 'RESULT BOOL '+str(bool(val)).lower()
            break
        else:
            _,b=stack.pop();_,a=stack.pop()
            v=funcs[op](a,b)
            if op<=4 and not -(2**63)<=v<2**63:
                terminal=f'TRAP overflow {pc}';break
            stack.append((1 if op<=4 else 2,int(v)))
        pc+=1
    assert len(events)<=len(ops)
    return terminal,'\n'.join(['CIB3-TRACE-v1','FORWARD',*events,'TERMINAL '+terminal,'BACKWARD',*reversed(events),'']),len(events)

def main(trace,plain):
    trace,plain=map(lambda s:Path(s).resolve(),(trace,plain))
    env=dict(os.environ);env.pop("DUR_STORAGE_ROOT",None)
    def run(p,e):
        r=subprocess.run([p],capture_output=True,env=e,check=True,timeout=10)
        assert not r.stderr,r.stderr
        return r.stdout
    for p in (trace,plain):assert run(p,env)==b'-1\n'
    rng=random.Random(50)
    extreme=("0","1","0-1","2097152*2097152*2097152",
             "(0-2097152)*2097152*2097152",
             "((0-2097152)*2097152*2097152)-1",
             "999999999*999999999*999999999")
    cases=set()
    for c,a,b in itertools.product(("true","false"),extreme,extreme):
        cases.add(f"if({c}){{return {a};}}else{{return {b};}}")
    for a,b,op in itertools.product(extreme,("0","1","(0-1)","2","(0-2)"),("+","-","*","<",">","==","!=")):
        cases.add(f"return ({a}){op}{b};")
    for _ in range(400):
        a,b=rng.choice(extreme),rng.choice(extreme)
        op=rng.choice(["+","-","*"])
        cmp=rng.choice(["<",">","==","!="])
        cases.add(f"int x=({a});int y=({b});bool flag=x{cmp}y;if(flag){{return x{op}y;}}else{{return y{op}x;}}")
    for a,b,c in itertools.product(("true","false"),repeat=3):
        cases.add(f"bool a={a};bool b={b};if({c}){{return a==b;}}else{{return a!=b;}}")
    cases.add('int a=1;int b=2;int c=3;int d=4;int e=5;int f=6;int g=7;int h=8;if(a<b){return a+b+c+d+e+f+g+h;}else{return h;}')
    with tempfile.TemporaryDirectory() as td:
        env['DUR_STORAGE_ROOT']=td
        for p in (trace,plain):assert run(p,env)==b'-2\n'
        src=Path(td)/'program.cib3'
        def check(p,data):
            src.write_bytes(data);result=run(p,env);assert src.read_bytes()==data
            return result
        total_events=0;total_traps=0
        for source in sorted(cases):
            expected=oracle(source.encode());assert not expected.startswith('ERR'),(source,expected)
            data=wire(expected)
            terminal,history,count=model(data)
            assert terminal==expected.splitlines()[-1],source
            actual=check(trace,data)
            assert actual==(history+'\n0\n').encode(),(source,history,actual)
            assert check(plain,data)==(terminal+'\n0\n').encode(),source
            total_events+=count;total_traps+=terminal.startswith('TRAP')
        # Both modes reject malformed programs without an event prefix.
        c=wire(oracle(b'if(true){return 1;}else{return 2;}'))
        for data in [c[:n] for n in range(len(c))]+[c+b'x',b'CIB2'+c[4:],b'CIB3\x02\xff\x0f']:
            a=check(trace,data);assert a.startswith(b'ERR ') and a==check(plain,data),(data,a)
        print(f'{len(cases)} exact paired traced/plain programs; {total_events} events per direction; {total_traps} terminal traps; {len(c)+3} exact invalid wire refusals; 4 scope checks')
if __name__=='__main__':main(*sys.argv[1:])
