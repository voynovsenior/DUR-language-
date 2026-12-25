"""Finite independent range lowering differential; no supplied user Rust is executed."""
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
        out.append(f'fn {name}(seed: i64) -> i64 {{let mut x:i64=seed; for i in {lo}i64..{hi}i64 {{x {op}= i; x ^= 17i64;}} x}}')
    return '\n'.join(out)+'\nfn main()->i64 {case5(42i64)}\n'

def oracle(n,x,mut):
    # XOR terms independently reduce; mutant uses word representation to cross-check
    # Rust signed 64-bit bitwise operations at both i64 endpoints.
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
            source=program(mut);p=wd/'original.rs';p.write_text(source)
            def typed(binary,*args,reject=False):return checked_invoke([binary,'typed',*args],wd,reject=reject)
            if not prior_ranges:
                typed(old,'import-source',p,'--from','rust',reject=True);counts['prior_refusals']+=1
            dur=wd/'source.dur';dur.write_bytes(typed(exe,'import-source',p,'--from','rust'))
            ir=wd/'source.durir';ir.write_bytes(typed(exe,'ir',dur));assert typed(exe,'ir',ir)==ir.read_bytes()
            if prior_ranges:
                assert typed(old,'import-source',p,'--from','rust')==dur.read_bytes()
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
            driver=wd/'driver.rs'
            code=source.replace('fn main()->i64','fn dur_fragment_main()->i64')
            def rnum(v):return f'{v}i64'
            driver.write_text(code+'\nfn main(){\n'+''.join(f'println!("{{}}",{r.name if r.name!="main" else "dur_fragment_main"}({",".join(map(rnum,r.args))}));\n' for r in rows)+'}\n')
            for opt,overflow in (('0','yes'),('3','no')):
                actual=wd/('native'+opt)
                checked_invoke([rustc,'--edition=2021','-C','opt-level='+opt,'-C','overflow-checks='+overflow,'-o',actual,driver],wd)
                check('native_rust_'+opt,[int(v) for v in checked_invoke([actual],wd).splitlines()])
            for f in (dur,ir,rec):check('vm',[a.value(a.vm(exe,f,r)) for r in rows])
            for t in ('c','rust','go','python'):check('reexport_'+t,tr.native_results(exe,ir,rows,t,cc,rustc,go))
        # Specifically reject normally reachable later-iteration hazards, even if an earlier visit is safe.
        for code in [
            'for i in 0i64..4i64 {x += i;}',
            'for i in -2i64..2i64 {x /= i;}',
            'for i in 0i64..33i64 {x |= i;}',
            'for i in 0i64..2i64 {i = x;}',
            'for i in 0i64..2i64 {x ^= i;} return i;',
            'for i in 0i64..=2i64 {x ^= i;}',
            'for i in 0i64..2i64 {break;}',
            'for i in 0i64..x {x ^= i;}',
        ]:
            p=root/'bad.rs';p.write_text(f'fn main()->i64 {{let mut x:i64=9223372036854775805i64; {code} x}}\n')
            dst=root/'unexpected.dur';checked_invoke([exe,'typed','import-source',p,'--from','rust','--out',dst],root,reject=True);assert not dst.exists();counts['refused_no_write']+=1
        # Older code including terminal/conditional writes must be byte-identical.
        for p in sorted((Path(__file__).resolve().parents[3]/'examples/genesis/import').glob('typed*.rs')):
            if p.name=='typed_rust_ranges.rs':continue
            outputs=[checked_invoke([b,'typed','import-source',p,'--from','rust'],root) for b in (exe,old)];assert outputs[0]==outputs[1]
            f=root/'old.dur';f.write_bytes(outputs[0]);assert checked_invoke([exe,'typed','ir',f],root)==checked_invoke([old,'typed','ir',f],root)
            counts['prior_source_wire_byte_exact']+=1
    return {'candidate_sha256':a.sha(exe.read_bytes()),'reference_sha256':a.sha(old.read_bytes()),'counts':dict(counts),'unexpected':0,'proof':False}

if __name__=='__main__':
    p=argparse.ArgumentParser()
    for flag in ('dur','reference','report'):p.add_argument('--'+flag,type=Path,required=True)
    for flag in ('rustc','go'):p.add_argument('--'+flag,required=True)
    p.add_argument('--reference-supports-rust-ranges',action='store_true');p.add_argument('--cc',default='cc');u=p.parse_args()
    u.report.write_text(json.dumps(qualify(u.dur.resolve(),u.reference.resolve(),u.cc,u.rustc,u.go,u.reference_supports_rust_ranges),indent=2)+'\n')
