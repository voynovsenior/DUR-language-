"""Independent typed two-helper composition oracle with strict first-trap semantics."""
import itertools, os, struct, subprocess, sys,tempfile
from pathlib import Path
from typed_entry_oracle import oracle,encode,args_wire
from typed_call_oracle import bundle as cib6

def bundle(kinds,ret,target,mapping,l,r):
    return b'CIB7'+cib6(kinds,ret,target,mapping,l,r)[4:]

def value(report):
    terminal=report.splitlines()[-1]
    if terminal.startswith('TRAP'):return terminal,None
    _,kind,raw=terminal.split()
    return terminal,int(raw) if kind=='I64' else raw=='true'

def main(emit,run):
    emit,run=Path(emit).resolve(),Path(run).resolve()
    env=dict(os.environ);env.pop("DUR_STORAGE_ROOT",None)
    def call(p,e):
        r=subprocess.run([p],capture_output=True,check=True,env=e,timeout=10)
        assert not r.stderr,r.stderr
        return r.stdout
    for p in (emit,run):assert call(p,env)==b'-1\n'
    values={1:(-2**63,-2**63+1,-2,-1,0,1,2,2**63-2,2**63-1),2:(False,True)}
    profiles=[
        ([1],1,b'pure int main(int a){return -a;}',[1],1,b'pure int main(int a){return a+1;}'),
        ([1],1,b'pure int main(int a){return a-1;}',[1],1,b'pure int main(int a){return -a;}'),
        ([1,1],1,b'pure int main(int a,int b){return a*b;}',[1],2,b'pure bool main(int a){return a<0;}'),
        ([2,1],1,b'pure int main(bool a,int b){if(a){return -b;}else{return b;}}',[1],2,b'pure bool main(int a){return a==0;}'),
        ([1],2,b'pure bool main(int a){return a>0;}',[2],1,b'pure int main(bool a){if(a){return 9;}else{return 3;}}'),
        ([2],2,b'pure bool main(bool a){return !a;}',[2],2,b'pure bool main(bool a){return a==false;}'),
        ([],1,b'pure int main(){return 42;}',[1],1,b'pure int main(int a){return 2*a;}')]
    totals={"I64":0,"BOOL":0,"FIRST":0,"SECOND":0}
    with tempfile.TemporaryDirectory() as td:
        env['DUR_STORAGE_ROOT']=td;root=Path(td)
        src,left,right,program,args=[root/x for x in ('source.dur','left.dur','right.dur','program.cib7','args.cia7')]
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
        for ls,lr,l,rs,rr,r in profiles:
            left.write_bytes(l);right.write_bytes(r)
            le=encode(oracle(l,tuple(values[k][0] for k in ls)))
            ri=encode(oracle(r,tuple(values[k][0] for k in rs)))
            for first in (0,1):
                fsig,fret,fsrc,ssig,sret,ssrc=(ls,lr,l,rs,rr,r) if first==0 else (rs,rr,r,ls,lr,l)
                if ssig!=[fret]:continue
                caller_kinds=fsig+[1,2] if fsig else []
                maps=[[j for j,t in enumerate(caller_kinds) if t==k] for k in fsig]
                for mapping in itertools.product(*maps):
                    declarations=','.join(('int' if k==1 else 'bool')+f' p{j}' for j,k in enumerate(caller_kinds))
                    inner,outer=('left','right') if first==0 else ('right','left')
                    source=f'pure {"int" if sret==1 else "bool"} main({declarations}){{return {outer}({inner}({",".join("p"+str(x) for x in mapping)}));}}'
                    src.write_bytes(source.encode());raw=bundle(caller_kinds,sret,first,mapping,le,ri)
                    assert check(emit)=='CIB7 '+raw.hex(),source;source_count+=1
                    program.write_bytes(raw)
                    options=[values[k] if j<2 else (values[k][0],values[k][-1]) for j,k in enumerate(caller_kinds)]
                    for v in itertools.product(*options):
                        args.write_bytes(b'CIA7'+args_wire(v)[4:])
                        fterm,fval=value(oracle(fsrc,tuple(v[j] for j in mapping)))
                        if fval is None: expected='FIRST '+fterm;key='FIRST'
                        else:
                            sterm,sval=value(oracle(ssrc,(fval,)))
                            if sval is None:expected='SECOND '+sterm;key='SECOND'
                            else:expected=sterm;key=sterm.split()[1]
                        got=check(run);assert got==expected,(source,v,expected,got)
                        totals[key]+=1
        l=profiles[0][2];r=profiles[0][5];left.write_bytes(l);right.write_bytes(r)
        le=encode(oracle(l,(0,)));ri=encode(oracle(r,(0,)))
        good=b'pure int main(int a){return right(left(a));}'
        invalid_source={
            b'pure bool main(int a){return right(left(a));}':'ERR call result',
            b'pure int main(bool a){return right(left(a));}':'ERR call type',
            b'pure int main(int a){return right(left());}':'ERR call arity',
            b'pure int main(int a){return right(right(a));}':'ERR caller order',
            b'pure int main(int a){return right(left(b));}':'ERR caller unknown'}
        for s,e in invalid_source.items():
            src.write_bytes(s);got=check(emit);assert got==e,(s,got,e)
        for n in range(len(good)):
            src.write_bytes(good[:n]);assert check(emit).startswith('ERR ')
        src.write_bytes(good)
        right.write_bytes(b'pure int main(bool b){return 0;}')
        assert check(emit)=='ERR second type'
        right.write_bytes(b'pure int main(int b,int c){return b+c;}')
        assert check(emit)=='ERR second arity'
        raw=bundle([1],1,0,[0],le,ri);program.write_bytes(raw)
        aw=b'CIA7'+args_wire((0,))[4:];args.write_bytes(aw)
        invalid={b'CIB6'+raw[4:]:'ERR bundle magic',raw+b'\x00':'ERR bundle trailing',
                 bundle([1],1,0,[1],le,ri):'ERR call slot',
                 bundle([2],1,0,[0],le,ri):'ERR call type',
                 bundle([1],2,0,[0],le,ri):'ERR call result',
                 bundle([1],1,0,[],le,ri):'ERR call arity',
                 bundle([1],1,0,[0],le,b'CIB4'+ri[4:]):'ERR right helper',
                 bundle([1],1,1,[0],b'CIB4'+le[4:],ri):'ERR left helper',
                 bundle([1],1,0,[0],le,encode(oracle(b'pure int main(bool b){return 0;}',(False,)))):'ERR second type',
                 bundle([1],1,0,[0],le,encode(oracle(b'pure int main(){return 0;}',()))):'ERR second arity'}
        for rawbad,e in invalid.items():
            program.write_bytes(rawbad);got=check(run);assert got==e,(rawbad.hex(),got,e)
        for n in range(len(raw)):
            program.write_bytes(raw[:n]);assert check(run).startswith('ERR bundle ')
        program.write_bytes(raw)
        for data,e in {aw+b'\x00':'ERR args trailing',b'CIA6'+aw[4:]:'ERR args magic',b'CIA7\x00'+aw[5:]:'ERR args count',aw[:5]+bytes([2])+aw[6:]:'ERR args type'}.items():
            args.write_bytes(data);assert check(run)==e
        for n in range(len(aw)):
            args.write_bytes(aw[:n]);assert check(run)==('ERR args length' if n<5 else 'ERR args truncated')
        print(f'{totals}; {source_count} exact source bundle compilations; {len(invalid_source)+2} malformed sources; {len(good)} source truncations; {len(invalid)} malformed bundles; {len(raw)} bundle truncations; 4 malformed arguments; {len(aw)} argument truncations; 7 scope/input checks')
if __name__=='__main__':main(*sys.argv[1:])
