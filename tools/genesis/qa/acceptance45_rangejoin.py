"""Independent sequential literal ranges/conditional join IR8 differential."""
import argparse, collections, itertools, json, random, sys, tempfile
from pathlib import Path
import acceptance32 as a
from acceptance34 import checked_invoke
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import trinity_ir8 as tr

LIMIT=1<<63
PROGS=[
    ('forward','int probe(int seed,bool b){mut int x=seed;for(int i in -3..2){x^=i;}if(b){x|=16;}else{x&=-8;}for(int j in 1..4){x^=j;}return x;}int main(){return probe(42,true);}',
     'x|=16;','x|=32;'),
    ('reverse','int probe(int seed,bool b){mut int x=seed;if(b){x^=7;}else{x|=16;}for(int i in -2..2){x^=i;}if(b){x&=-4;}else{x^=9;}return x;}int main(){return probe(42,true);}',
     'x^=9;','x^=11;'),
    ('empty','int probe(int seed,bool b){mut int x=seed;for(int i in 4..0){x^=i;}if(b){x^=17;}else{x^=19;}for(int j in 3..3){x^=j;}return x;}int main(){return probe(42,true);}',
     'x^=19;','x^=23;')]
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

PRIOR=[
 ('int main(){mut int x=0;for(int i in 0..2){x+=i;}for(int i in 0..2){x+=i;}return x;}',2),
 ('int main(){mut int x=0;for(int i in 0..3){x+=i;}if(true){x=42;}else{x=0;}return x;}',42)]
BAD=[
 'int main(){mut int x=0;for(int i in 0..33){x+=i;}if(true){x+=1;}else{x=0;}return x;}',
 'int main(){mut int x=0;for(int i in 0..1){if(i==1){x=1;}else{x=2;}}for(int j in 0..1){x+=j;}return x;}',
 'int main(){mut int x=0;for(int i in 0..1){x+=i;}if(true){for(int j in 0..1){x+=j;}}else{x=0;}return x;}',
 'int f(){mut int x=0;for(int i in 0..0){x=f();}if(true){x=1;}else{x=2;}return x;}int main(){return f();}',
 'int main(){mut int x=0;for(int i in 0..1){x+=i;}for(int j in 0..1){j=0;}return x;}',
 'int main(){mut int x=0;'+''.join(f'for(int j{i} in 0..1){{x^=j{i};}}' for i in range(9))+'return x;}']
def qualify(exe,old,cc,rustc,go,reference_supports_mixed=False):
    counts=collections.Counter();rng=random.Random(48811)
    seeds=[-LIMIT,LIMIT-1,-1,0,1,42]+[rng.randint(-LIMIT,LIMIT-1) for i in range(8)]
    with tempfile.TemporaryDirectory() as td:
        root=Path(td)
        for label,program,before,after in PROGS:
            for mut in (False,True):
                wd=root/f'{label}-{mut}';wd.mkdir()
                source=program.replace(before,after) if mut else program
                assert (source!=program)==mut
                p=wd/'source.dur';p.write_text(source)
                def typed(binary,*args,reject=False):return checked_invoke([binary,'typed',*args],wd,reject=reject)
                absent=wd/'old.durir'
                if reference_supports_mixed:
                    old_wire=typed(old,'ir',p)
                    counts['mixed_prior_wire_exact']+=1
                else:
                    typed(old,'ir',p,'--out',absent,reject=True);assert not absent.exists() and p.read_text()==source;counts['prior_refusals_no_write']+=1
                ir=wd/'source.durir';ir.write_bytes(typed(exe,'ir',p));assert typed(exe,'ir',ir)==ir.read_bytes()
                if reference_supports_mixed: assert ir.read_bytes()==old_wire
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
                for f in (p,ir,rec):check('vm',[a.value(a.vm(exe,f,r)) for r in rows])
                for t in ('c','rust','go','python'):check('native_'+t,tr.native_results(exe,ir,rows,t,cc,rustc,go))
        p=root/'legacy.dur';dst=root/'unexpected.durir'
        for source,want in PRIOR:
            p.write_text(source)
            if reference_supports_mixed:
                assert checked_invoke([old,'typed','ir',p],root)==checked_invoke([exe,'typed','ir',p],root)
                assert a.value(a.vm(old,p,a.Case('main',(),want)))==want
                counts['historical_admission_preserved']+=1
            else:
                checked_invoke([old,'typed','ir',p,'--out',dst],root,reject=True);assert not dst.exists()
                counts['historical_refusal_now_admitted']+=1
            assert a.value(a.vm(exe,p,a.Case('main',(),want)))==want
        for source in BAD:
            p.write_text(source)
            for binary in (exe,old):
                checked_invoke([binary,'typed','ir',p,'--out',dst],root,reject=True);assert not dst.exists() and p.read_text()==source;counts['refused_no_write']+=1
        for p in (Path(__file__).resolve().parents[3]/'examples/genesis').glob('*.dur'):
            prev=__import__('subprocess').run([old,'typed','ir',p],capture_output=True,timeout=10)
            if prev.returncode==0:
                assert checked_invoke([exe,'typed','ir',p],root)==prev.stdout;counts['prior_wire_exact']+=1
    return {'candidate_sha256':a.sha(exe.read_bytes()),'reference_sha256':a.sha(old.read_bytes()),'counts':dict(counts),'unexpected':0,'proof':False}

if __name__=='__main__':
    p=argparse.ArgumentParser()
    for flag in ('dur','reference','report'):p.add_argument('--'+flag,type=Path,required=True)
    for flag in ('rustc','go'):p.add_argument('--'+flag,required=True)
    p.add_argument('--cc',default='cc');p.add_argument('--reference-supports-mixed-ranges',action='store_true');u=p.parse_args()
    u.report.write_text(json.dumps(qualify(u.dur.resolve(),u.reference.resolve(),u.cc,u.rustc,u.go,u.reference_supports_mixed_ranges),indent=2)+'\n')
