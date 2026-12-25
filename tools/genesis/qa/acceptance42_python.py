"""Finite independent range lowering differential; no supplied user Python is executed."""
import argparse, collections, json, random, subprocess, sys, tempfile
from pathlib import Path
import acceptance32 as a
from acceptance34 import checked_invoke
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import trinity_ir8 as tr

LIMIT=1<<63
BOUNDS=[(-LIMIT,-LIMIT+2),(-5,1),(-1,1),(3,3),(4,-4),(0,32),(LIMIT-3,LIMIT-1),(-2,3)]
def program(mut):
    out=[]
    for n,(lo,hi) in enumerate(BOUNDS):
        name=f'case{n}';op='|' if mut else '^'
        out.append(f'def {name}(seed: int) -> int:\n    x: int = seed\n    for i in range({lo}, {hi}):\n        x {op}= i\n        x ^= 17\n    return x\n')
    return '\n'.join(out)+'\ndef main() -> int:\n    return case5(42)\n'

def oracle(n,x,mut):
    # XOR terms independently reduce; mutant uses word representation to cross-check
    # Python signed infinite bitwise operations at both i64 endpoints.
    lo,hi=BOUNDS[n];mask=(1<<64)-1;v=x&mask
    for bit in range(64):
        state=bool(v&(1<<bit))
        for off in range(max(0,hi-lo)):
            ib=bool(((lo+off)&mask)&(1<<bit))
            state=(state or ib) if mut else (state!=ib)
            state=state!=bool(17&(1<<bit))
        if state:v|=1<<bit
        else:v &= ~(1<<bit)
    return v-(1<<64) if v>=LIMIT else v

def qualify(exe,old,cc,rustc,go,prior_ranges=False):
    counts=collections.Counter();rng=random.Random(71392)
    seeds=[-LIMIT,LIMIT-1,-1,0,1,42]+[rng.randint(-LIMIT,LIMIT-1) for i in range(8)]
    spec=[(f'case{i}',(x,),i,x) for i in range(len(BOUNDS)) for x in seeds]+[('main',(),5,42)]
    with tempfile.TemporaryDirectory() as td:
        root=Path(td)
        for mut in (False,True):
            wd=root/str(mut);wd.mkdir()
            source=program(mut);p=wd/'original.py';p.write_text(source)
            def typed(binary,*args,reject=False):return checked_invoke([binary,'typed',*args],wd,reject=reject)
            if not prior_ranges:
                typed(old,'import-source',p,'--from','python',reject=True);counts['prior_refusals']+=1
            dur=wd/'source.dur';dur.write_bytes(typed(exe,'import-source',p,'--from','python'))
            ir=wd/'source.durir';ir.write_bytes(typed(exe,'ir',dur));assert typed(exe,'ir',ir)==ir.read_bytes()
            if prior_ranges:
                assert typed(old,'import-source',p,'--from','python')==dur.read_bytes()
                assert typed(old,'ir',dur)==ir.read_bytes();counts['prior_range_source_wire_exact']+=1
            rec=wd/'recovered.dur';rec.write_bytes(typed(exe,'recover',ir))
            assert a.structural(typed(exe,'ir',rec))==a.structural(ir.read_bytes());counts['structural_recovery']+=1
            rows=[a.Case(name,args,oracle(n,x,mut)) for name,args,n,x in spec]
            baseline=[oracle(n,x,False) for _,_,n,x in spec]
            want=[r.result for r in rows];delta=sum(v!=w for v,w in zip(want,baseline))
            assert (delta>0)==mut
            def check(route,actual):
                assert actual==want,(route,list(zip(actual,want))[:12])
                counts[('mutant_' if mut else 'original_')+route]+=len(want)
                if mut:counts['expected_changed_observations']+=delta
            driver=wd/'driver.py';driver.write_text(source+'\n'+''.join(f'print({r.name}({",".join(map(str,r.args))}))\n' for r in rows))
            check('cpython',[int(v) for v in checked_invoke([sys.executable,'-I',driver],wd).splitlines()])
            for f in (dur,ir,rec):check('vm',[a.value(a.vm(exe,f,r)) for r in rows])
            for t in ('c','rust','go','python'):check('reexport_'+t,tr.native_results(exe,ir,rows,t,cc,rustc,go))
        # Specifically reject normally reachable later-iteration hazards, even if an earlier visit is safe.
        for init,lo,hi,body,tail in [
            ('9223372036854775805',0,4,'x += i','return x'),
            ('42',-2,2,'x //= i','return x'),
            ('7',2,5,'x //= -3','return x'),
            ('1',0,33,'x |= i','return x'),
            ('1',0,2,'x ^= i','return i'),
            ('1',0,2,'i = x','return x'),
            ('1',2,0,'x = True','return x'),
        ]:
            p=root/'bad.py';p.write_text(f'def main() -> int:\n    x: int = {init}\n    for i in range({lo}, {hi}):\n        {body}\n    {tail}\n')
            dst=root/'unexpected.dur';checked_invoke([exe,'typed','import-source',p,'--from','python','--out',dst],root,reject=True);assert not dst.exists();counts['refused_no_write']+=1
        # Older code including terminal/conditional writes must be byte-identical.
        for p in sorted((Path(__file__).resolve().parents[3]/'examples/genesis/import').glob('typed*.py')):
            if p.name in ("typed_python_ranges.py","typed_python_range_joins.py"):continue
            outputs=[checked_invoke([b,'typed','import-source',p,'--from','python'],root) for b in (exe,old)];assert outputs[0]==outputs[1]
            f=root/'old.dur';f.write_bytes(outputs[0]);assert checked_invoke([exe,'typed','ir',f],root)==checked_invoke([old,'typed','ir',f],root)
            counts['prior_source_wire_byte_exact']+=1
    return {'candidate_sha256':a.sha(exe.read_bytes()),'reference_sha256':a.sha(old.read_bytes()),'counts':dict(counts),'unexpected':0,'proof':False}

if __name__=='__main__':
    p=argparse.ArgumentParser()
    for flag in ('dur','reference','report'):p.add_argument('--'+flag,type=Path,required=True)
    for flag in ('rustc','go'):p.add_argument('--'+flag,required=True)
    p.add_argument('--reference-supports-python-ranges',action='store_true');p.add_argument('--cc',default='cc');u=p.parse_args()
    u.report.write_text(json.dumps(qualify(u.dur.resolve(),u.reference.resolve(),u.cc,u.rustc,u.go,u.reference_supports_python_ranges),indent=2)+'\n')
