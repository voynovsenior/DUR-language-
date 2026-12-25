"""Finite independent range lowering differential; no supplied user C11 is executed."""
import argparse, collections, json, random, subprocess, sys, tempfile
from pathlib import Path
import acceptance32 as a
import acceptance39 as prior_c
from acceptance34 import checked_invoke
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import trinity_ir8 as tr

LIMIT=1<<63
BOUNDS=[(-LIMIT,-LIMIT+2),(-5,1),(-1,1),(3,3),(4,-4),(0,32),(LIMIT-3,LIMIT-1),(-2,3)]
def cnum(n):
    if n==-LIMIT:return 'INT64_MIN'
    if n==LIMIT-1:return 'INT64_MAX'
    return ('-' if n<0 else '')+f'INT64_C({abs(n)})'

def program(mut):
    out=[prior_c.HEAD]
    for n,(lo,hi) in enumerate(BOUNDS):
        name=f'case{n}';op='|' if mut else '^'
        out.append(f'int64_t {name}(int64_t seed) {{int64_t x=seed; for (int64_t i={cnum(lo)}; i<{cnum(hi)}; i++) {{x {op}= i; x ^= INT64_C(17);}} return x;}}')
    return '\n'.join(out)+'\nint64_t main(void){return case5(INT64_C(42));}\n'

def oracle(n,x,mut):
    # XOR terms independently reduce; mutant uses word representation to cross-check
    # C11 signed 64-bit bitwise operations at both i64 endpoints.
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

def qualify(exe,old,cc,rustc,go,prior_ranges=False,reference_supports_c_mixed=False,examples_dir=None):
    counts=collections.Counter();rng=random.Random(71392)
    seeds=[-LIMIT,LIMIT-1,-1,0,1,42]+[rng.randint(-LIMIT,LIMIT-1) for i in range(8)]
    spec=[(f'case{i}',(x,),i,x) for i in range(len(BOUNDS)) for x in seeds]+[('main',(),5,42)]
    with tempfile.TemporaryDirectory() as td:
        root=Path(td)
        for mut in (False,True):
            wd=root/str(mut);wd.mkdir()
            source=program(mut);p=wd/'original.c';p.write_text(source)
            def typed(binary,*args,reject=False):return checked_invoke([binary,'typed',*args],wd,reject=reject)
            if not prior_ranges:
                typed(old,'import-source',p,'--from','c',reject=True);counts['prior_refusals']+=1
            dur=wd/'source.dur';dur.write_bytes(typed(exe,'import-source',p,'--from','c'))
            ir=wd/'source.durir';ir.write_bytes(typed(exe,'ir',dur));assert typed(exe,'ir',ir)==ir.read_bytes()
            if prior_ranges:
                assert typed(old,'import-source',p,'--from','c')==dur.read_bytes()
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
            for opt in ('O0','O2'):
                check('native_C11_'+opt,prior_c.native(wd,source,rows,cc,opt))
            for f in (dur,ir,rec):check('vm',[a.value(a.vm(exe,f,r)) for r in rows])
            for t in ('c','rust','go','python'):check('reexport_'+t,tr.native_results(exe,ir,rows,t,cc,rustc,go))
        # Specifically reject normally reachable later-iteration hazards, even if an earlier visit is safe.
        for code in [
            'for(int64_t i=INT64_C(0);i<INT64_C(4);i++){x += i;}',
            'for(int64_t i=-INT64_C(2);i<INT64_C(2);i++){x /= i;}',
            'for(int64_t i=INT64_C(0);i<INT64_C(33);i++){x |= i;}',
            'for(int64_t i=INT64_C(0);i<INT64_C(2);i++){i = x;}',
            'for(int64_t i=INT64_C(0);i<INT64_C(2);i++){x ^= i;}return i;',
            'for(int64_t i=INT64_C(0);i<INT64_C(2);i--){x ^= i;}',
            'for(int64_t i=INT64_C(0);i<INT64_C(2);i++){break;}',
            'for(int64_t i=INT64_C(0);i<x;i++){x ^= i;}',
        ]:
            p=root/'bad.c';p.write_text(prior_c.HEAD+f'int64_t main(void){{int64_t x=INT64_C(9223372036854775805);{code}return x;}}\n')
            dst=root/'unexpected.dur';checked_invoke([exe,'typed','import-source',p,'--from','c','--out',dst],root,reject=True);assert not dst.exists();counts['refused_no_write']+=1
        # Older code including terminal/conditional writes must be byte-identical.
        paths=examples_dir or Path(__file__).resolve().parents[3]/'examples/genesis/import'
        for p in sorted(paths.glob('typed*.c')):
            if p.name=='typed_c_ranges.c' and not prior_ranges:continue
            output=checked_invoke([exe,'typed','import-source',p,'--from','c'],root)
            f=root/'old.dur';f.write_bytes(output);wire=checked_invoke([exe,'typed','ir',f],root)
            if p.name=='typed_c_range_joins.c':
                # Phase52 deliberately adds this single new fixture. On a
                # pre-mixed reference, only the exact old multiple-loop
                # refusal is allowed; candidate must actually execute it.
                # All other examples remain strictly byte-exact.
                old_result=subprocess.run([old,'typed','import-source',p,'--from','c'],cwd=root,capture_output=True,timeout=30)
                if old_result.returncode:
                    assert not reference_supports_c_mixed and old_result.stdout==b'' and old_result.stderr==b'DUR Genesis: typed C admits one range per function\n',old_result
                    counts['known_pre_mixed_fixture_refusal']+=1
                else:
                    assert not old_result.stderr and old_result.stdout==output
                    assert checked_invoke([old,'typed','ir',f],root)==wire
                    counts['prior_source_wire_byte_exact']+=1
                cases=[a.Case('main',(),42),a.Case('empty',(),42),a.Case('edge',(),LIMIT-2)]
                for seed in (-LIMIT,-1,0,42,LIMIT-1):
                    for flag in (False,True):
                        x=seed
                        for i in range(-2,3):x^=i
                        if flag:x^=20
                        for j in range(1,3):x^=j
                        cases.append(a.Case('sample',(seed,flag),x))
                want=[r.result for r in cases]
                w=root/'mixed-example.durir';w.write_bytes(wire)
                recovered=root/'mixed-recovered.dur';recovered.write_bytes(checked_invoke([exe,'typed','recover',w],root))
                assert a.structural(checked_invoke([exe,'typed','ir',recovered],root))==a.structural(wire)
                for route in (f,w,recovered):
                    assert [a.value(a.vm(exe,route,r)) for r in cases]==want;counts['mixed_fixture_execution_checks']+=len(cases)
                for opt in ('O0','O2'):
                    assert prior_c.native(root,p.read_text(),cases,cc,opt)==want;counts['mixed_fixture_execution_checks']+=len(cases)
                continue
            assert output==checked_invoke([old,'typed','import-source',p,'--from','c'],root)
            assert wire==checked_invoke([old,'typed','ir',f],root)
            counts['prior_source_wire_byte_exact']+=1
    return {'candidate_sha256':a.sha(exe.read_bytes()),'reference_sha256':a.sha(old.read_bytes()),'counts':dict(counts),'unexpected':0,'proof':False}

if __name__=='__main__':
    p=argparse.ArgumentParser()
    for flag in ('dur','reference','report'):p.add_argument('--'+flag,type=Path,required=True)
    for flag in ('rustc','go'):p.add_argument('--'+flag,required=True)
    p.add_argument('--reference-supports-c-ranges',action='store_true');p.add_argument('--reference-supports-c-mixed',action='store_true');p.add_argument('--examples-dir',type=Path);p.add_argument('--cc',default='cc');u=p.parse_args()
    u.report.write_text(json.dumps(qualify(u.dur.resolve(),u.reference.resolve(),u.cc,u.rustc,u.go,u.reference_supports_c_ranges,u.reference_supports_c_mixed,u.examples_dir.resolve() if u.examples_dir else None),indent=2)+'\n')
