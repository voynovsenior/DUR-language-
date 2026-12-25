"""Independent call bundle source construction, exact wire, selected callee and reordered args."""
import itertools, os, struct, subprocess, sys, tempfile
from pathlib import Path
from typed_entry_oracle import oracle,encode,args_wire

def bundle(kinds,ret,target,mapping,left,right):
    return b'CIB6'+bytes([len(kinds),*kinds,ret,target,len(mapping),*mapping])+struct.pack('<H',len(left))+left+struct.pack('<H',len(right))+right

def main(emit,run):
    emit,run=Path(emit).resolve(),Path(run).resolve()
    env=dict(os.environ);env.pop("DUR_STORAGE_ROOT",None)
    def call(p,e):
        r=subprocess.run([p],capture_output=True,check=True,env=e,timeout=10)
        assert not r.stderr,r.stderr
        return r.stdout
    for p in (emit,run):assert call(p,env)==b'-1\n'
    profiles=[
        ([1,1],1,b'pure int main(int a,int b){return a-b;}',b'pure int main(int a,int b){return a+b;}'),
        ([1,1],2,b'pure bool main(int a,int b){return a<b;}',b'pure bool main(int a,int b){return a==b;}'),
        ([2,1],1,b'pure int main(bool a,int b){if(a){return -b;}else{return b;}}',b'pure int main(bool a,int b){if(!a){return -b;}else{return b;}}'),
        ([2,2],2,b'pure bool main(bool a,bool b){return a==b;}',b'pure bool main(bool a,bool b){return a!=b;}'),
        ([],1,b'pure int main(){return 42;}',b'pure int main(){return 9;}')]
    values={1:(-2**63,-2,-1,0,1,2,2**63-1),2:(False,True)}
    totals={"I64":0,"BOOL":0,"overflow":0}
    with tempfile.TemporaryDirectory() as td:
        env['DUR_STORAGE_ROOT']=td;root=Path(td)
        src,left,right,program,args=[root/x for x in ('source.dur','left.dur','right.dur','program.cib6','args.cia6')]
        for p in (emit,run):assert call(p,env)==b'-2\n'
        src.write_bytes(b'');assert call(emit,env)==b'-3\n'
        left.write_bytes(b'');assert call(emit,env)==b'-4\n'
        program.write_bytes(b'');assert call(run,env)==b'-3\n'
        def check(p):
            files=[(f,f.read_bytes()) for f in (src,left,right,program,args) if f.exists()]
            result=call(p,env);assert all(f.read_bytes()==v for f,v in files)
            assert result.endswith(b'\n0\n'),result
            return result[:-3].decode()
        source_count=0
        for sig,ret,l,r in profiles:
            left.write_bytes(l);right.write_bytes(r)
            le=encode(oracle(l,tuple(values[k][0] for k in sig)))
            ri=encode(oracle(r,tuple(values[k][0] for k in sig)))
            # Caller has extra slots, may reorder or duplicate compatible arguments.
            caller_kinds=sig+[1,2] if sig else []
            choices=[[j for j,t in enumerate(caller_kinds) if t==k] for k in sig]
            for target,mapping in itertools.product((0,1),itertools.product(*choices)):
                declarations=','.join(('int' if k==1 else 'bool')+f' p{j}' for j,k in enumerate(caller_kinds))
                source=f'pure {"int" if ret==1 else "bool"} main({declarations}){{return {"left" if target==0 else "right"}({",".join("p"+str(x) for x in mapping)});}}'
                src.write_bytes(source.encode())
                raw=bundle(caller_kinds,ret,target,mapping,le,ri)
                assert check(emit)=='CIB6 '+raw.hex(),source;source_count+=1
                program.write_bytes(raw)
                # Full extrema on first two args, two contrast patterns on remaining.
                choices_values=[values[k] if j<2 else (values[k][0],values[k][-1]) for j,k in enumerate(caller_kinds)]
                for v in itertools.product(*choices_values):
                    args.write_bytes(b'CIA6'+args_wire(v)[4:])
                    oracle_report=oracle((l,r)[target],tuple(v[j] for j in mapping))
                    expected=oracle_report.splitlines()[-1]
                    got=check(run);assert got==expected,(source,v,expected,got)
                    totals[expected.split()[1]]+=1
        le=encode(oracle(profiles[0][2],(0,0)));ri=encode(oracle(profiles[0][3],(0,0)))
        left.write_bytes(profiles[0][2]);right.write_bytes(profiles[0][3])
        good=b'pure int main(int a,int b){return left(a,b);}'
        malformed_source={
            b'pure bool main(int a,int b){return left(a,b);}':'ERR call result',
            b'pure int main(int a){return left(a);}':'ERR call arity',
            b'pure int main(int a,bool b){return left(a,b);}':'ERR call type',
            b'pure int main(int a,int b){return left(a,c);}':'ERR caller unknown',
            b'pure int main(int a,int a){return left(a,a);}':'ERR caller duplicate',
            b'pure int main(int a,int b){return other(a,b);}':'ERR caller target',
            b'pure int main(int a,int b){return left(a+1,b);}':'ERR caller argument'}
        for s,e in malformed_source.items():
            src.write_bytes(s);got=check(emit);assert got==e,(s,got,e)
        for n in range(len(good)):
            src.write_bytes(good[:n]);assert check(emit).startswith('ERR ')
        src.write_bytes(good);right.write_bytes(b'pure bool main(){return 1;}')
        assert check(emit).startswith('ERR right ERR type ')
        raw=bundle([1,1],1,0,[0,1],le,ri);program.write_bytes(raw)
        aw=b'CIA6'+args_wire((1,2))[4:]
        args.write_bytes(aw)
        invalid={b'CIB5'+raw[4:]:'ERR bundle magic',raw+b'\x00':'ERR bundle trailing',
                 bundle([1,1],1,0,[0,2],le,ri):'ERR call slot',
                 bundle([1,2],1,0,[0,1],le,ri):'ERR call type',
                 bundle([1,1],2,0,[0,1],le,ri):'ERR call result',
                 bundle([1,1],1,0,[0],le,ri):'ERR call arity',
                 bundle([1,1],1,0,[0,1],le,b'CIB4'+ri[4:]):'ERR right helper',
                 bundle([1,1],1,1,[0,1],b'CIB4'+le[4:],ri):'ERR left helper'}
        for rawbad,e in invalid.items():
            program.write_bytes(rawbad);got=check(run);assert got==e,(rawbad.hex(),got,e)
        for n in range(len(raw)):
            program.write_bytes(raw[:n]);assert check(run).startswith('ERR bundle ')
        program.write_bytes(raw)
        for data,e in {aw+b'\x00':'ERR args trailing',b'CIA5'+aw[4:]:'ERR args magic',b'CIA6\x01'+aw[5:]:'ERR args count',aw[:5]+bytes([2])+aw[6:]:'ERR args type'}.items():
            args.write_bytes(data);assert check(run)==e
        for n in range(len(aw)):
            args.write_bytes(aw[:n]);assert check(run)==('ERR args length' if n<5 else 'ERR args truncated')
        print(f'{totals}; {source_count} exact source bundle compilations; {len(malformed_source)+1} malformed sources; {len(good)} source truncations; {len(invalid)} malformed bundles; {len(raw)} bundle truncations; 4 malformed arguments; {len(aw)} argument truncations; 7 scope/input checks')
if __name__=='__main__':main(*sys.argv[1:])
