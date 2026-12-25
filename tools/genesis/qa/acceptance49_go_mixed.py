"""Independent sequential Go literal range/conditional Morph differential."""
import argparse, collections, itertools, json, random, sys, tempfile
from pathlib import Path
import acceptance32 as a
from acceptance34 import checked_invoke
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import trinity_ir8 as tr

LIMIT=1<<63
PROGS=[
    ('forward','package main\nfunc probe(seed int64,b bool) int64 {var x int64=seed; for i:=int64(-3);i<int64(2);i++{x ^= i}; if b {x |= 16} else {x &= -8}; for i:=int64(1);i<int64(4);i++{x ^= i}; return x}\nfunc main() int64 {return probe(42,true)}\n','x |= 16','x |= 32'),
    ('reverse','package main\nfunc probe(seed int64,b bool) int64 {var x int64=seed; if b {x ^= 7} else {x |= 16}; for i:=int64(-2);i<int64(2);i++{x ^= i}; if b {x &= -4} else {x ^= 9}; return x}\nfunc main() int64 {return probe(42,true)}\n','x ^= 9','x ^= 11'),
    ('empty','package main\nfunc probe(seed int64,b bool) int64 {var x int64=seed; for i:=int64(4);i<int64(0);i++{x ^= i};if b {x ^= 17} else {x ^= 19};for i:=int64(3);i<int64(3);i++{x ^= i};return x}\nfunc main() int64 {return probe(42,true)}\n','x ^= 19','x ^= 23')]
def oracle(label,x,b,mut):
    if label=='forward':
        for i in range(-3,2):x^=i
        x=(x|(32 if mut else 16)) if b else x&-8
        for j in range(1,4):x^=j
    elif label=='reverse':
        x=x^7 if b else x|16
        for i in range(-2,2):x^=i
        x=x&-4 if b else x^(11 if mut else 9)
    else:x^=(17 if b else 23 if mut else 19)
    return x

BAD=[
'for i:=int64(0);i<int64(2);i++{x^=i}; x^=i; for i:=int64(0);i<int64(2);i++{x^=i}',
'for i:=int64(0);i<int64(2);i++{x^=i}; for j:=int64(0);j<int64(2);j++{x^=i}',
'for i:=int64(0);i<int64(2);i++{x^=i}; for i:=int64(0);i<x;i++{x^=i}',
'for i:=int64(0);i<int64(2);i++{x^=i}; for i:=int64(0);i<int64(2);i++{break}',
'for i:=int64(0);i<int64(2);i++{x^=i}; for i:=int64(0);i<int64(2);i++{i=x}',
'for i:=int64(0);i<int64(2);i++{x^=i}; if i==1{x^=7}else{x^=5}',
'for i:=int64(0);i<int64(2);i++{x^=i}; for i:=int64(0);i<int64(2);i--{x^=i}',
'for i:=int64(0);i<int64(2);i++{x^=i}; for j:=int64(0);j<int64(33);j++{x^=j}']
def qualify(exe,old,cc,rustc,go,examples_dir,reference_supports_go_mixed=False):
    counts=collections.Counter();rng=random.Random(48811)
    seeds=[-LIMIT,LIMIT-1,-1,0,1,42]+[rng.randint(-LIMIT,LIMIT-1) for i in range(8)]
    with tempfile.TemporaryDirectory() as td:
        root=Path(td)
        for label,program,before,after in PROGS:
            for mut in (False,True):
                wd=root/f'{label}-{mut}';wd.mkdir()
                source=program.replace(before,after) if mut else program
                assert (source!=program)==mut
                py=wd/'source.go';py.write_text(source)
                def typed(binary,*args,reject=False):return checked_invoke([binary,'typed',*args],wd,reject=reject)
                if label!='reverse' and not reference_supports_go_mixed:
                    absent=wd/'old.dur';typed(old,'import-source',py,'--from','go','--out',absent,reject=True);assert not absent.exists() and py.read_text()==source;counts['prior_refusals_no_write']+=1
                p=wd/'source.dur';p.write_bytes(typed(exe,'import-source',py,'--from','go'))
                ir=wd/'source.durir';ir.write_bytes(typed(exe,'ir',p));assert typed(exe,'ir',ir)==ir.read_bytes()
                if label=='reverse' or reference_supports_go_mixed:
                    assert typed(old,'import-source',py,'--from','go')==p.read_bytes()
                    assert typed(old,'ir',p)==ir.read_bytes();counts['prior_mixed_source_wire_exact']+=1
                rec=wd/'recovered.dur';rec.write_bytes(typed(exe,'recover',ir))
                assert a.structural(typed(exe,'ir',rec))==a.structural(ir.read_bytes());counts['structural_recovery']+=1
                spec=[('probe',(x,b),x,b) for x,b in itertools.product(seeds,(False,True))]+[('main',(),42,True)]
                rows=[a.Case(name,args,oracle(label,x,b,mut)) for name,args,x,b in spec]
                baseline=[oracle(label,x,b,False) for _,_,x,b in spec]
                want=[r.result for r in rows];delta=sum(v!=w for v,w in zip(want,baseline))
                assert (delta>0)==mut
                def check(route,actual):
                    assert actual==want,(route,list(zip(actual,want))[:12])
                    counts[('mutant_' if mut else 'original_')+route]+=len(want)
                    if mut:counts['expected_changed_observations']+=delta
                driver=wd/'driver.go'
                code=source.replace('package main','package main\nimport "fmt"',1).replace('func main() int64','func dur_fragment_main() int64')
                driver.write_text(code+'\nfunc main(){\n'+''.join(f'fmt.Println({r.name if r.name!="main" else "dur_fragment_main"}({",".join(str(v).lower() for v in r.args)}))\n' for r in rows)+'}\n')
                for name,flags in [('default',[]),('O0',['-gcflags=-N -l'])]:
                    native=wd/('native-'+name);checked_invoke([go,'build','-trimpath',*flags,'-o',native,driver],wd)
                    check('native_go_'+name,[int(v) for v in checked_invoke([native],wd).splitlines()])
                for f in (p,ir,rec):check('vm',[a.value(a.vm(exe,f,r)) for r in rows])
                for t in ('c','rust','go','python'):check('native_'+t,tr.native_results(exe,ir,rows,t,cc,rustc,go))
        p=root/'bad.go';dst=root/'unexpected.dur'
        for body in BAD:
            source='package main\nfunc main() int64 {var x int64=0;'+body+';return x}\n';p.write_text(source)
            for binary in (exe,old):
                checked_invoke([binary,'typed','import-source',p,'--from','go','--out',dst],root,reject=True);assert not dst.exists() and p.read_text()==source;counts['refused_no_write']+=1
        for p in sorted(examples_dir.glob('typed*.go')):
            if p.name=='typed_go_range_joins.go' and not reference_supports_go_mixed:continue
            outputs=[checked_invoke([b,'typed','import-source',p,'--from','go'],root) for b in (exe,old)];assert outputs[0]==outputs[1]
            f=root/'old.dur';f.write_bytes(outputs[0]);assert checked_invoke([exe,'typed','ir',f],root)==checked_invoke([old,'typed','ir',f],root);counts['prior_source_wire_exact']+=1
    return {'candidate_sha256':a.sha(exe.read_bytes()),'reference_sha256':a.sha(old.read_bytes()),'counts':dict(counts),'unexpected':0,'proof':False}

if __name__=='__main__':
    p=argparse.ArgumentParser()
    for flag in ('dur','reference','report'):p.add_argument('--'+flag,type=Path,required=True)
    for flag in ('rustc','go'):p.add_argument('--'+flag,required=True)
    p.add_argument('--examples-dir',type=Path,default=Path(__file__).resolve().parents[3]/'examples/genesis/import');p.add_argument('--reference-supports-go-mixed',action='store_true');p.add_argument('--cc',default='cc');u=p.parse_args()
    u.report.write_text(json.dumps(qualify(u.dur.resolve(),u.reference.resolve(),u.cc,u.rustc,u.go,u.examples_dir.resolve(),u.reference_supports_go_mixed),indent=2)+'\n')
