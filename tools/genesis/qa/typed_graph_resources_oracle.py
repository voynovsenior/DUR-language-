"""Enumerate both static paths independently, compare graph resource bounds and actual traces."""
import itertools,os,re,struct,subprocess,sys,tempfile
from pathlib import Path
from typed_entry_oracle import oracle,encode,args_wire
from typed_graph_oracle import bundle
from typed_graph_trace_oracle import model as trace_model

def bound(wire):
    ops=[];pos=5
    for _ in range(wire[4]):
        op=wire[pos];pos+=1;arg=0
        if op==1:arg=struct.unpack_from('<q',wire,pos)[0];pos+=8
        elif op in (5,12,13,14,15,21,22):arg=wire[pos];pos+=1
        ops.append((op,arg))
    assert pos==len(wire)
    results=[]
    for choice in (False,True):
        pc=depth=local=steps=peak=0
        while True:
            op,arg=ops[pc];steps+=1
            if op in (21,22):local+=1
            elif op in (1,5,12):depth+=1
            elif op in (13,14):local+=1;depth-=1
            elif op==16:
                depth-=1
                if not choice:pc=ops.index((17,0))+1;continue
            elif op==17:pc=ops.index((18,0))+1;continue
            elif op==18:pass
            elif op==15:break
            elif op in (19,20):pass
            else:depth-=1
            peak=max(peak,depth+local);pc+=1
        results.append((steps,peak))
    return max(a for a,b in results),max(b for a,b in results)
def caps(stages,helpers,count):
    bounds=[bound(helpers[t]) for t,k,m in stages]
    return sum(a for a,b in bounds),max([count+3]+[count+i+b for i,(a,b) in enumerate(bounds)])
def slots(line):
    groups=re.findall(r'(?:STACK|LOCALS|GRAPH) \[([^\]]*)\]',line)
    return sum(len(x.split(',')) for x in groups if x)

def main(admit,trace):
    admit,trace=Path(admit).resolve(),Path(trace).resolve()
    env=dict(os.environ);env.pop("DUR_STORAGE_ROOT",None)
    def call(p,e):
        r=subprocess.run([p],capture_output=True,check=True,env=e,timeout=10)
        assert not r.stderr,r.stderr
        return r.stdout
    for p in (admit,trace):assert call(p,env)==b'-1\n'
    values=(-2**63,-2,-1,0,1,2,2**63-1)
    profiles=[
        ([1],[(0,1,[0]),(1,1,[1]),(2,1,[2])],
         [b'pure int main(int a){return -a;}',b'pure int main(int a){return a+1;}',b'pure int main(int a){return a*2;}']),
        ([1,2],[(0,1,[0,1]),(1,2,[2]),(2,1,[3,0])],
         [b'pure int main(int a,bool b){if(b){return -a;}else{return a;}}',b'pure bool main(int a){return a<0;}',b'pure int main(bool a,int b){if(a){return b-1;}else{return b+1;}}']),
        ([1,2],[(2,1,[0,1]),(0,1,[2]),(1,1,[0,3])],
         [b'pure int main(int a){int x=a+1;int y=x*2;return x+y;}',b'pure int main(int a,int b){return a*b;}',b'pure int main(int a,bool b){if(b){return a;}else{return -a;}}']),
        ([2],[(0,2,[0]),(2,2,[1]),(1,2,[0,2])],
         [b'pure bool main(bool a){return !a;}',b'pure bool main(bool a,bool b){return a==b;}',b'pure bool main(bool a){return !!a;}']),
        ([1,2],[(0,1,[0,1]),(1,1,[2]),(2,1,[3])],
         [b'pure int main(int a,bool b){if(b){return a;}else{return 2097152*2097152*2097152;}}',
          b'pure int main(int a){int x=1;int y=2;int z=3;return a+(x*(y+z));}',
          b'pure int main(int a){if(true){return a;}else{return a*123456789*987654321;}}'])]
    def defaultargs(s):
        sig=s.split(b'main(',1)[1].split(b')',1)[0].split(b',')
        return tuple(False if a.startswith(b'bool ') else 0 for a in sig if a)
    totals={"admit":0,"fuel":0,"slots":0};traces=actual_peak=actual_steps=0;skips=0
    with tempfile.TemporaryDirectory() as td:
        env['DUR_STORAGE_ROOT']=td;root=Path(td)
        program,args,fuel,cap=[root/x for x in ('program.cib8','args.cia8','fuel.cif8','cap.cir8')]
        for p in (admit,trace):assert call(p,env)==b'-2\n'
        program.write_bytes(b'')
        for p in (admit,trace):assert call(p,env)==b'-3\n'
        args.write_bytes(b'')
        for p in (admit,trace):assert call(p,env)==b'-4\n'
        def check(p):
            files=[(f,f.read_bytes()) for f in (program,args,fuel,cap) if f.exists()]
            result=call(p,env);assert all(f.read_bytes()==v for f,v in files)
            assert result.endswith(b'\n0\n'),result
            return result
        for kinds,stages,sources in profiles:
            helpers=[encode(oracle(s,defaultargs(s))) for s in sources]
            raw=bundle(kinds,stages[-1][1],stages,helpers);program.write_bytes(raw)
            maxsteps,maxslots=caps(stages,helpers,len(kinds))
            header=f'BOUND FUEL {maxsteps} SLOTS {maxslots}\n'
            for v in itertools.product(*(values if k==1 else (False,True) for k in kinds)):
                args.write_bytes(b'CIA8'+args_wire(v)[4:])
                fuel.write_bytes(b'CIF8'+struct.pack('<H',maxsteps))
                history,terminal,n,r=trace_model(stages,helpers,v,maxsteps)
                actual=check(trace);assert actual==(history+'\n0\n').encode()
                assert 'exhausted' not in terminal
                events=history.split('TERMINAL ',1)[0].splitlines()
                peak=max((slots(line) for line in events),default=0)
                assert peak<=maxslots and n<=maxsteps,(v,peak,maxslots,n,maxsteps)
                actual_peak+=peak;actual_steps+=n;traces+=1
                if n<maxsteps:skips+=1
                for f,s in {(maxsteps,maxslots),(maxsteps-1,maxslots),(maxsteps,maxslots-1),(0,0),(240,47)}:
                    cap.write_bytes(b'CIR8'+struct.pack('<HB',f,s))
                    if f<maxsteps:expected=header+'REJECTED FUEL';totals['fuel']+=1
                    elif s<maxslots:expected=header+'REJECTED SLOTS';totals['slots']+=1
                    else:expected=header+'ADMITTED\n'+terminal;totals['admit']+=1
                    got=check(admit);assert got==(expected+'\n0\n').encode(),(v,f,s,expected,got)
        malformed={b'CIR8':'ERR resource length',b'CIR8\x00\x00\x00\x00':'ERR resource length',b'CIR7\x00\x00\x00':'ERR resource magic',b'CIR8\xf1\x00\x00':'ERR resource range',b'CIR8\x00\x00\x30':'ERR resource range'}
        for data,e in malformed.items():
            cap.write_bytes(data);assert check(admit)==(e+'\n0\n').encode()
        # Invalid helper graph fails closed even when resource cap is zero.
        cap.write_bytes(b'CIR8\x00\x00\x00');old=program.read_bytes()
        program.write_bytes(b'CIB7'+old[4:]);assert check(admit)==b'ERR graph magic\n0\n'
        bad_helpers=list(helpers);bad_helpers[0]=b'CIB4'+helpers[0][4:]
        program.write_bytes(bundle(kinds,stages[-1][1],stages,bad_helpers))
        assert check(admit)==b'ERR graph helper\n0\n'
        bad_stages=[(stages[0][0],stages[0][1],[len(kinds)]),*stages[1:]]
        program.write_bytes(bundle(kinds,stages[-1][1],bad_stages,helpers))
        assert check(admit)==b'ERR graph reference\n0\n'
        program.write_bytes(old);args.write_bytes(b'CIA7'+args.read_bytes()[4:])
        assert b'REJECTED FUEL' in check(admit) # a resource rejection needs no runtime argument evaluation
        cap.write_bytes(b'CIR8\xf0\x00\x2f')
        assert b'ADMITTED\nERR args magic' in check(admit)
        print(f'{totals}; {traces} exact actual trace/bound comparisons ({skips} below worst-case), {actual_steps} charged units and {actual_peak} summed live-slot peaks; 5 malformed caps; 5 priority/unsupported checks; 8 scope/input checks')
if __name__=='__main__':main(*sys.argv[1:])
