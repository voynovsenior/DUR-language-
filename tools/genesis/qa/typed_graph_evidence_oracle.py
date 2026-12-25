"""Independent CIP8 exact wire oracle, branch enumeration and hostile evidence mutations."""
import hashlib,itertools,os,struct,subprocess,sys,tempfile
from pathlib import Path
from typed_entry_oracle import oracle,encode
from typed_graph_oracle import bundle

def paths(wire):
    ops=[];pos=5
    for _ in range(wire[4]):
        op=wire[pos];pos+=1;arg=0
        if op==1:arg=struct.unpack_from('<q',wire,pos)[0];pos+=8
        elif op in (5,12,13,14,15,21,22):arg=wire[pos];pos+=1
        ops.append((op,arg))
    assert pos==len(wire)
    results=[]
    for choice in (True,False):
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
    return results

def evidence(raw,kinds,stages,helpers):
    out=b'CIP8'+hashlib.sha256(raw).digest()
    fuel=0;slots=len(kinds)+3
    for i,(target,kind,mapping) in enumerate(stages):
        a,b=paths(helpers[target]);peak=max(a[1],b[1])
        out+=bytes([i,target,a[0],b[0],peak,len(kinds)+i])
        fuel+=max(a[0],b[0]);slots=max(slots,len(kinds)+i+peak)
    return out+struct.pack('<HB',fuel,slots),f'EVIDENCE OK FUEL {fuel} SLOTS {slots}'

def main(emit,verify):
    emit,verify=Path(emit).resolve(),Path(verify).resolve()
    env=dict(os.environ);env.pop("DUR_STORAGE_ROOT",None)
    def call(p,e):
        r=subprocess.run([p],capture_output=True,check=True,env=e,timeout=10)
        assert not r.stderr,r.stderr
        return r.stdout
    for p in (emit,verify):assert call(p,env)==b'-1\n'
    profiles=[
        [([1],1,b'pure int main(int a){return -a;}'),([1],1,b'pure int main(int a){return a+1;}'),([1],1,b'pure int main(int a){return a*2;}')],
        [([1,1],1,b'pure int main(int a,int b){int x=a+b;return x-b;}'),([1],2,b'pure bool main(int a){if(a<0){return true;}else{return a==0;}}'),([2,1],1,b'pure int main(bool a,int b){if(a){return b;}else{return -b;}}')],
        [([2],2,b'pure bool main(bool a){return !a;}'),([2,2],2,b'pure bool main(bool a,bool b){return a==b;}'),([2],1,b'pure int main(bool a){if(a){return 9;}else{return 2097152*2097152*2097152;}}')]]
    generated={}
    for profile in profiles:
        helpers=[encode(oracle(s,tuple(False if k==2 else 0 for k in sig))) for sig,kind,s in profile]
        caller=[1,1,2] if profile!=profiles[2] else [2,2]
        for order in itertools.permutations(range(3)):
            for mode in (0,1,2):
                kinds=list(caller);stages=[]
                for target in order:
                    sig,kind,_=profile[target];mapping=[]
                    for j,t in enumerate(sig):
                        opts=[i for i,v in enumerate(kinds) if v==t]
                        if not opts:break
                        mapping.append(opts[-1] if mode==1 else opts[(mode+j)%len(opts)])
                    if len(mapping)!=len(sig):break
                    stages.append((target,kind,mapping));kinds.append(kind)
                if len(stages)!=3:continue
                raw=bundle(caller,stages[-1][1],stages,helpers)
                generated[raw]=evidence(raw,caller,stages,helpers)
    with tempfile.TemporaryDirectory() as td:
        env['DUR_STORAGE_ROOT']=td;root=Path(td)
        program,proof=[root/x for x in ('program.cib8','proof.cip8')]
        for p in (emit,verify):assert call(p,env)==b'-2\n'
        program.write_bytes(b'');assert call(verify,env)==b'-3\n'
        def check(p):
            files=[(f,f.read_bytes()) for f in (program,proof) if f.exists()]
            result=call(p,env);assert all(f.read_bytes()==v for f,v in files)
            assert result.endswith(b'\n0\n'),result
            return result[:-3].decode()
        mutated=truncated=0
        for raw,(wire,expected) in generated.items():
            program.write_bytes(raw);proof.write_bytes(wire)
            assert check(emit)=='CIP8 '+wire.hex();assert check(verify)==expected
            for i in range(len(wire)):
                damaged=wire[:i]+bytes([wire[i]^1])+wire[i+1:];proof.write_bytes(damaged)
                assert check(verify)==('ERR evidence magic' if i<4 else 'ERR evidence graph pin' if i<36 else 'ERR evidence claim'),(i,raw.hex(),damaged.hex())
                mutated+=1
            for i in range(len(wire)):
                proof.write_bytes(wire[:i]);assert check(verify)=='ERR evidence length';truncated+=1
            proof.write_bytes(wire+b'\x00');assert check(verify)=='ERR evidence length';truncated+=1
        raw,second=list(generated)[:2]
        proof.write_bytes(generated[raw][0]);program.write_bytes(second);assert check(verify)=='ERR evidence graph pin'
        # Recomputed graph digest cannot authenticate invalid graph topology.
        bad=bytearray(raw);argc=bad[4];firstmap=6+argc+3
        if bad[firstmap-1]:bad[firstmap]=argc
        else:bad[6+argc]=3
        bad=bytes(bad);proof.write_bytes(b'CIP8'+hashlib.sha256(bad).digest()+generated[raw][0][36:])
        program.write_bytes(bad);assert check(verify).startswith('ERR graph ')
        print(f'{len(generated)} exact evidence wires plus {len(generated)} native recomputation verifications; {mutated} single-byte mutation refusals; {truncated} framing refusals; 2 graph mismatch/invalidity checks; 5 scope/input checks')
if __name__=='__main__':main(*sys.argv[1:])
