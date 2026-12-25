"""Independent sequential C11 literal range/conditional Morph differential."""
import argparse, collections, itertools, json, random, sys, tempfile
from pathlib import Path
import acceptance32 as a
import acceptance39 as prior_c
from acceptance34 import checked_invoke
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import trinity_ir8 as tr

LIMIT=1<<63
PROGS=[
    ('forward',prior_c.HEAD+'int64_t probe(int64_t seed,bool b){int64_t x=seed;for(int64_t i=-INT64_C(3);i<INT64_C(2);i++){x^=i;}if(b){x|=INT64_C(16);}else{x&=-INT64_C(8);}for(int64_t i=INT64_C(1);i<INT64_C(4);i++){x^=i;}return x;}int64_t main(void){return probe(INT64_C(42),true);}','x|=INT64_C(16)','x|=INT64_C(32)'),
    ('reverse',prior_c.HEAD+'int64_t probe(int64_t seed,bool b){int64_t x=seed;if(b){x^=INT64_C(7);}else{x|=INT64_C(16);}for(int64_t i=-INT64_C(2);i<INT64_C(2);i++){x^=i;}if(b){x&=-INT64_C(4);}else{x^=INT64_C(9);}return x;}int64_t main(void){return probe(INT64_C(42),true);}','x^=INT64_C(9)','x^=INT64_C(11)'),
    ('empty',prior_c.HEAD+'int64_t probe(int64_t seed,bool b){int64_t x=seed;for(int64_t i=INT64_C(4);i<INT64_C(0);i++){x^=i;}if(b){x^=INT64_C(17);}else{x^=INT64_C(19);}for(int64_t i=INT64_C(3);i<INT64_C(3);i++){x^=i;}return x;}int64_t main(void){return probe(INT64_C(42),true);}','x^=INT64_C(19)','x^=INT64_C(23)')]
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
'for(int64_t i=INT64_C(0);i<INT64_C(2);i++){x^=i;}x^=i;for(int64_t i=INT64_C(0);i<INT64_C(2);i++){x^=i;}',
'for(int64_t i=INT64_C(0);i<INT64_C(2);i++){x^=i;}for(int64_t j=INT64_C(0);j<INT64_C(2);j++){x^=i;}',
'for(int64_t i=INT64_C(0);i<INT64_C(2);i++){x^=i;}for(int64_t i=INT64_C(0);i<x;i++){x^=i;}',
'for(int64_t i=INT64_C(0);i<INT64_C(2);i++){x^=i;}for(int64_t i=INT64_C(0);i<INT64_C(2);i++){break;}',
'for(int64_t i=INT64_C(0);i<INT64_C(2);i++){x^=i;}for(int64_t i=INT64_C(0);i<INT64_C(2);i++){i=x;}',
'for(int64_t i=INT64_C(0);i<INT64_C(2);i++){x^=i;}if(i==INT64_C(1)){x^=INT64_C(7);}else{x^=INT64_C(5);}',
'for(int64_t i=INT64_C(0);i<INT64_C(2);i++){x^=i;}for(int64_t i=INT64_C(0);i<INT64_C(2);i--){x^=i;}',
'for(int64_t i=INT64_C(0);i<INT64_C(2);i++){x^=i;}for(int64_t j=INT64_C(0);j<INT64_C(33);j++){x^=j;}']
def qualify(exe,old,cc,rustc,go,examples_dir,reference_supports_c_mixed=False):
    counts=collections.Counter();rng=random.Random(48811)
    seeds=[-LIMIT,LIMIT-1,-1,0,1,42]+[rng.randint(-LIMIT,LIMIT-1) for i in range(8)]
    with tempfile.TemporaryDirectory() as td:
        root=Path(td)
        for label,program,before,after in PROGS:
            for mut in (False,True):
                wd=root/f'{label}-{mut}';wd.mkdir()
                source=program.replace(before,after) if mut else program
                assert (source!=program)==mut
                py=wd/'source.c';py.write_text(source)
                def typed(binary,*args,reject=False):return checked_invoke([binary,'typed',*args],wd,reject=reject)
                if label!='reverse' and not reference_supports_c_mixed:
                    absent=wd/'old.dur';typed(old,'import-source',py,'--from','c','--out',absent,reject=True);assert not absent.exists() and py.read_text()==source;counts['prior_refusals_no_write']+=1
                p=wd/'source.dur';p.write_bytes(typed(exe,'import-source',py,'--from','c'))
                ir=wd/'source.durir';ir.write_bytes(typed(exe,'ir',p));assert typed(exe,'ir',ir)==ir.read_bytes()
                if label=='reverse' or reference_supports_c_mixed:
                    assert typed(old,'import-source',py,'--from','c')==p.read_bytes()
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
                for opt in ('O0','O2'):
                    check('native_C11_'+opt,prior_c.native(wd,source,rows,cc,opt))
                for f in (p,ir,rec):check('vm',[a.value(a.vm(exe,f,r)) for r in rows])
                for t in ('c','rust','go','python'):check('native_'+t,tr.native_results(exe,ir,rows,t,cc,rustc,go))
        p=root/'bad.c';dst=root/'unexpected.dur'
        for body in BAD:
            source=prior_c.HEAD+'int64_t main(void){int64_t x=INT64_C(0);'+body+'return x;}\n';p.write_text(source)
            for binary in (exe,old):
                checked_invoke([binary,'typed','import-source',p,'--from','c','--out',dst],root,reject=True);assert not dst.exists() and p.read_text()==source;counts['refused_no_write']+=1
        for p in sorted(examples_dir.glob('typed*.c')):
            if p.name=='typed_c_range_joins.c' and not reference_supports_c_mixed:continue
            outputs=[checked_invoke([b,'typed','import-source',p,'--from','c'],root) for b in (exe,old)];assert outputs[0]==outputs[1]
            f=root/'old.dur';f.write_bytes(outputs[0]);assert checked_invoke([exe,'typed','ir',f],root)==checked_invoke([old,'typed','ir',f],root);counts['prior_source_wire_exact']+=1
    return {'candidate_sha256':a.sha(exe.read_bytes()),'reference_sha256':a.sha(old.read_bytes()),'counts':dict(counts),'unexpected':0,'proof':False}

if __name__=='__main__':
    p=argparse.ArgumentParser()
    for flag in ('dur','reference','report'):p.add_argument('--'+flag,type=Path,required=True)
    for flag in ('rustc','go'):p.add_argument('--'+flag,required=True)
    p.add_argument('--examples-dir',type=Path,default=Path(__file__).resolve().parents[3]/'examples/genesis/import');p.add_argument('--reference-supports-c-mixed',action='store_true');p.add_argument('--cc',default='cc');u=p.parse_args()
    u.report.write_text(json.dumps(qualify(u.dur.resolve(),u.reference.resolve(),u.cc,u.rustc,u.go,u.examples_dir.resolve(),u.reference_supports_c_mixed),indent=2)+'\n')
