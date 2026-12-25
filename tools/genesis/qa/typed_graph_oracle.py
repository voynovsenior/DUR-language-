"""Independent CIB8 topological graph and first stage trap differential."""
import itertools,os,struct,subprocess,sys,tempfile
from pathlib import Path
from typed_entry_oracle import oracle,encode,args_wire
from typed_compose_oracle import value

def bundle(kinds,ret,stages,helpers):
    out=b'CIB8'+bytes([len(kinds),*kinds,ret])
    for target,kind,slots in stages:out+=bytes([target,kind,len(slots),*slots])
    for helper in helpers:out+=struct.pack('<H',len(helper))+helper
    return out

def main(emit,run):
    emit,run=Path(emit).resolve(),Path(run).resolve()
    env=dict(os.environ);env.pop("DUR_STORAGE_ROOT",None)
    def call(p,e):
        r=subprocess.run([p],capture_output=True,check=True,env=e,timeout=10)
        assert not r.stderr,r.stderr
        return r.stdout
    for p in (emit,run):assert call(p,env)==b'-1\n'
    values={1:(-2**63,-2,-1,0,1,2,2**63-1),2:(False,True)}
    profiles=[
        [([1],1,b'pure int main(int a){return -a;}'),([1],1,b'pure int main(int a){return a+1;}'),([1],1,b'pure int main(int a){return a*2;}')],
        [([1,1],1,b'pure int main(int a,int b){return a-b;}'),([1],2,b'pure bool main(int a){return a>0;}'),([2,1],1,b'pure int main(bool a,int b){if(a){return b;}else{return -b;}}')],
        [([2],2,b'pure bool main(bool a){return !a;}'),([2,2],2,b'pure bool main(bool a,bool b){return a==b;}'),([2],1,b'pure int main(bool a){if(a){return 9;}else{return 3;}}')]]
    totals={"I64":0,"BOOL":0,"0":0,"1":0,"2":0}
    names=['left','middle','right']
    with tempfile.TemporaryDirectory() as td:
        env['DUR_STORAGE_ROOT']=td;root=Path(td)
        src,left,middle,right,program,args=[root/x for x in ('source.dur','left.dur','middle.dur','right.dur','program.cib8','args.cia8')]
        for p in (emit,run):assert call(p,env)==b'-2\n'
        src.write_bytes(b'');assert call(emit,env)==b'-3\n'
        left.write_bytes(b'');assert call(emit,env)==b'-4\n'
        middle.write_bytes(b'');assert call(emit,env)==b'-5\n'
        program.write_bytes(b'');assert call(run,env)==b'-3\n'
        def check(p):
            files=[(f,f.read_bytes()) for f in (src,left,middle,right,program,args) if f.exists()]
            result=call(p,env);assert all(f.read_bytes()==v for f,v in files)
            assert result.endswith(b'\n0\n'),result
            return result[:-3].decode()
        source_count=0
        for profile in profiles:
            for file,(_,_,s) in zip((left,middle,right),profile):file.write_bytes(s)
            helpers=[encode(oracle(s,tuple(values[k][0] for k in sig))) for sig,kind,s in profile]
            caller=[1,1,2] if profile!=profiles[2] else [2,2]
            for order in itertools.permutations(range(3)):
                # Two policies: first/mixed independent inputs, or newest available
                # result if type-compatible, retaining fanout and duplicate mappings.
                for mode in (0,1,2):
                    kinds=list(caller);stages=[]
                    for target in order:
                        sig,kind,_=profile[target];mapping=[]
                        for j,t in enumerate(sig):
                            options=[i for i,v in enumerate(kinds) if v==t]
                            if not options:break
                            slot=options[-1] if mode==1 else options[(mode+j)%len(options)]
                            mapping.append(slot)
                        if len(mapping)!=len(sig):break
                        stages.append((target,kind,mapping));kinds.append(kind)
                    if len(stages)!=3:continue
                    ret=stages[-1][1]
                    decl=','.join(('int' if k==1 else 'bool')+f' p{j}' for j,k in enumerate(caller))
                    nameslots=[f'p{j}' for j in range(len(caller))]
                    body=''
                    for i,(target,kind,mapping) in enumerate(stages):
                        prefix=('int' if kind==1 else 'bool')+f' x{i}=' if i<2 else 'return '
                        body+=prefix+names[target]+'('+','.join(nameslots[j] for j in mapping)+');'
                        nameslots.append(f'x{i}')
                    source=f'pure {"int" if ret==1 else "bool"} main({decl}){{{body}}}'
                    src.write_bytes(source.encode());raw=bundle(caller,ret,stages,helpers)
                    assert check(emit)=='CIB8 '+raw.hex(),source;source_count+=1
                    program.write_bytes(raw)
                    for v in itertools.product(*(values[k] for k in caller)):
                        args.write_bytes(b'CIA8'+args_wire(v)[4:]);state=list(v)
                        for i,(target,kind,mapping) in enumerate(stages):
                            term,val=value(oracle(profile[target][2],tuple(state[j] for j in mapping)))
                            if val is None:expected=f'STAGE {i} '+term;key=str(i);break
                            state.append(val)
                        else:expected=term;key=term.split()[1]
                        got=check(run);assert got==expected,(source,v,expected,got)
                        totals[key]+=1
        profile=profiles[0]
        for file,(_,_,s) in zip((left,middle,right),profile):file.write_bytes(s)
        helpers=[encode(oracle(s,(0,))) for sig,kind,s in profile]
        good=b'pure int main(int a){int x=left(a);int y=middle(x);return right(y);}'
        malformed_source={
          b'pure int main(int a){int x=left(x);int y=middle(x);return right(y);}':'ERR graph reference',
          b'pure int main(int a){int x=left(y);int y=middle(x);return right(y);}':'ERR graph reference',
          b'pure int main(int a){int x=left(a);int y=left(x);return right(y);}':'ERR graph target repeat',
          b'pure int main(int a){bool x=left(a);int y=middle(x);return right(y);}':'ERR graph result',
          b'pure int main(bool a){int x=left(a);int y=middle(x);return right(y);}':'ERR graph type',
          b'pure int main(int a){int x=left();int y=middle(x);return right(y);}':'ERR graph arity',
          b'pure int main(int a){int a=left(a);int y=middle(a);return right(y);}':'ERR caller duplicate'}
        for s,e in malformed_source.items():
            src.write_bytes(s);got=check(emit);assert got==e,(s,got,e)
        for n in range(len(good)):
            src.write_bytes(good[:n]);assert check(emit).startswith('ERR ')
        stages=[(0,1,[0]),(1,1,[1]),(2,1,[2])]
        raw=bundle([1],1,stages,helpers);aw=b'CIA8'+args_wire((0,))[4:]
        args.write_bytes(aw)
        bads={b'CIB7'+raw[4:]:'ERR graph magic',raw+b'\x00':'ERR graph trailing',
              bundle([1],1,[(0,1,[1]),*stages[1:]],helpers):'ERR graph reference',
              bundle([1],1,[(0,1,[2]),*stages[1:]],helpers):'ERR graph reference',
              bundle([1],1,[stages[0],(1,1,[2]),stages[2]],helpers):'ERR graph reference',
              bundle([1],1,[stages[0],(0,1,[1]),stages[2]],helpers):'ERR graph target repeat',
              bundle([1],1,[(0,1,[]),*stages[1:]],helpers):'ERR graph arity',
              bundle([2],1,stages,helpers):'ERR graph type',
              bundle([1],1,[(0,2,[0]),*stages[1:]],helpers):'ERR graph result',
              bundle([1],1,stages,[helpers[0],helpers[1],b'CIB4'+helpers[2][4:]]):'ERR graph helper'}
        for malformed,e in bads.items():
            program.write_bytes(malformed);got=check(run);assert got==e,(malformed.hex(),got,e)
        for n in range(len(raw)):
            program.write_bytes(raw[:n]);assert check(run).startswith('ERR graph ')
        program.write_bytes(raw)
        for data,e in {aw+b'\x00':'ERR args trailing',b'CIA7'+aw[4:]:'ERR args magic',b'CIA8\x00'+aw[5:]:'ERR args count',aw[:5]+bytes([2])+aw[6:]:'ERR args type'}.items():
            args.write_bytes(data);assert check(run)==e
        for n in range(len(aw)):
            args.write_bytes(aw[:n]);assert check(run)==('ERR args length' if n<5 else 'ERR args truncated')
        print(f'{totals}; {source_count} exact source bundle compilations; {len(malformed_source)} malformed sources; {len(good)} source truncations; {len(bads)} malformed graphs; {len(raw)} graph truncations; 4 malformed arguments; {len(aw)} argument truncations; 8 scope/input checks')
if __name__=='__main__':main(*sys.argv[1:])
