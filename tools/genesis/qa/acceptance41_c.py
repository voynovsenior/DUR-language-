#!/usr/bin/env python3
"""Independent C11 conditional scalar root writes, finite differential."""
import argparse,itertools,json,sys,tempfile
from pathlib import Path
import acceptance32 as a
import acceptance39 as prior_c
from acceptance34 import checked_invoke
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import trinity_ir8 as tr
S=prior_c.HEAD+'''int64_t choose(bool a,bool b,int64_t seed){int64_t x=seed;int64_t y=INT64_C(3);if(a){x^=INT64_C(7);y=INT64_C(21);}else{x&=-INT64_C(8);y+=INT64_C(18);}y+=INT64_C(21);if(b){x|=INT64_C(16);}else{x^=INT64_C(5);}return x^y;}
int64_t known(bool a){int64_t x=-INT64_C(7);if(a){x+=INT64_C(1);x/=INT64_C(3);}else{x=-INT64_C(2);}x*=-INT64_C(21);return x;}
int64_t reset(bool a,int64_t seed){int64_t x=INT64_C(42);if(a){x=seed;}else{x=INT64_C(7);}const int64_t old=x;x=INT64_C(40);x+=INT64_C(2);return x^old;}
bool flip(bool a,bool b){bool x=a;if(b){x=!x;}else{x=false;}return x;}
int64_t main(void){return known(true);}
'''
THREE=prior_c.HEAD+'''int64_t choose(bool a,bool b,bool c,int64_t seed){int64_t x=seed;if(a){x^=INT64_C(3);}else{x&=INT64_C(15);}if(b){x|=INT64_C(32);}else{x^=INT64_C(9);}if(c){x&=-INT64_C(2);}else{x^=INT64_C(1);}return x;}
int64_t main(void){return choose(true,true,true,INT64_C(8));}
'''
BAD=[
 'int64_t f(bool a){int64_t x=INT64_C(1);if(a){x=INT64_C(2);}else{x=INT64_C(3);}x+=INT64_C(1);return x;}',
 'int64_t f(bool a){int64_t x=INT64_C(1);if(a){x=INT64_C(2);}else{x=INT64_C(3);}x/=INT64_C(0);return x;}',
 'int64_t f(void){int64_t x=INT64_C(42);if(true){x=INT64_C(42);}else{x=INT64_MAX;x+=INT64_C(1);}return x;}',
 'int64_t f(void){int64_t x=-INT64_C(7);if(true){x=INT64_C(42);}else{x>>=INT64_C(1);}return x;}',
 'int64_t f(bool a){int64_t x=INT64_C(1);if(a){x=INT64_C(2);}return x;}',
 'int64_t f(bool a){int64_t x=INT64_C(1);if(a){const int64_t y=INT64_C(2);x=y;}else{x=INT64_C(3);}return x;}',
 'int64_t f(bool a){int64_t x=INT64_C(1);if(a){x=INT64_C(2);}else{x=INT64_C(3);return x;}return x;}',
 'int64_t f(bool a,bool b){int64_t x=INT64_C(1);if(a){if(b){x=INT64_C(2);}else{x=INT64_C(3);}}else{x=INT64_C(4);}return x;}',
 'int64_t f(bool a,int64_t x){if(a){x=INT64_C(2);}else{x=INT64_C(3);}return x;}',
]
def oracle(row,mut=False):
    if row.name in ('main','known'):return 42
    if row.name=='flip':
        aa,b=row.args;return not aa if b else False
    if row.name=='reset':
        aa,seed=row.args;return 42^(seed if aa else 7)
    aa,b,x=row.args
    x=x^7 if aa else x&-8
    x=x|16 if b else x^(3 if mut else 5)
    return x^42
def oracle3(row,mut=False):
    aa,b,cc,x=(True,True,True,8) if row.name=='main' else row.args
    x=x^3 if aa else x&15
    x=x|32 if b else x^(5 if mut else 9)
    return x&-2 if cc else x^1
def qualify(binary,reference,rustc,go,cc,reference_supports_c_joins=False):
    binary=binary.resolve(strict=True);reference=reference.resolve(strict=True);stats={};counts={}
    def count(k):counts[k]=counts.get(k,0)+1
    def compare(key,values,original,expected):
        assert len(values)==len(expected)==len(original) and all(a.same(x,y) for x,y in zip(values,expected)),(key,[(x,y) for x,y in zip(values,expected) if not a.same(x,y)][:8])
        entry=stats.setdefault(key,{'tested':0,'mismatches':0,'expected_mismatches':0,'unexpected':[]})
        entry['tested']+=len(values);entry['mismatches']+=sum(not a.same(x,y) for x,y in zip(values,original));entry['expected_mismatches']+=sum(not a.same(x,y) for x,y in zip(expected,original))
        assert entry['mismatches']==entry['expected_mismatches']
    ed=prior_c.EDGES
    rows=[a.Case('choose',(aa,b,x),0) for aa,b,x in itertools.product((False,True),(False,True),ed)]+[a.Case('known',(x,),42) for x in (False,True)]+[a.Case('reset',(b,x),0) for b,x in itertools.product((False,True),ed)]+[a.Case('flip',(aa,b),False) for aa,b in itertools.product((False,True),repeat=2)]+[a.Case('main',(),42)]
    rows=[a.Case(v.name,v.args,oracle(v)) for v in rows]
    rows3=[a.Case('choose',(aa,b,cc,x),0) for aa,b,cc,x in itertools.product((False,True),(False,True),(False,True),ed)]+[a.Case('main',(),0)]
    rows3=[a.Case(v.name,v.args,oracle3(v)) for v in rows3]
    with tempfile.TemporaryDirectory(prefix='dur-phase44-c-join-qa-') as td:
        root=Path(td)
        def typed(*args,exe=binary,reject=False):return checked_invoke([exe,'typed',*args],root,reject=reject)
        previous=root/'prior.c'
        corpus,_=prior_c.corpus()
        for batch in (corpus[:45],corpus[-45:]):
            previous.write_text(prior_c.source(batch))
            now=typed('import-source',previous,'--from','c');assert now==typed('import-source',previous,'--from','c',exe=reference);count('exact-prior-source')
            p=root/'prior.dur';p.write_bytes(now);assert typed('ir',p)==typed('ir',p,exe=reference);count('exact-prior-wire')
        for label,program,rs,calc,old,new in [('two',S,rows,oracle,'x^=INT64_C(5)','x^=INT64_C(3)'),('three',THREE,rows3,oracle3,'x^=INT64_C(9)','x^=INT64_C(5)')]:
            for mut in (False,True):
                wd=root/f'{label}-{mut}';wd.mkdir()
                text=program.replace(old,new) if mut else program
                p=wd/'original.c';p.write_text(text)
                if not reference_supports_c_joins:
                    typed('import-source',p,'--from','c',exe=reference,reject=True);count('prior-join-refusal')
                out=wd/'source.dur';out.write_bytes(typed('import-source',p,'--from','c'))
                ir=wd/'source.durir';ir.write_bytes(typed('ir',out));assert typed('ir',ir)==ir.read_bytes()
                if reference_supports_c_joins:
                    assert typed('import-source',p,'--from','c',exe=reference)==out.read_bytes()
                    assert typed('ir',out,exe=reference)==ir.read_bytes()
                    count('prior-join-exact-source-and-wire')
                rec=wd/'recovered.dur';typed('recover',ir,'--out',rec);assert a.structural(typed('ir',rec))==a.structural(ir.read_bytes());count('recovery')
                expect=[calc(x,mut) for x in rs];orig=[x.result for x in rs]
                for opt in ('O0','O2'):compare(f'{mut}-{label}-original-{opt}',prior_c.native(wd,text,rs,cc,opt),orig,expect)
                for route,f in [('source',out),('wire',ir),('recovered',rec)]:compare(f'{mut}-{label}-{route}',[a.value(a.vm(binary,f,row)) for row in rs],orig,expect)
                prev_bool=tr.BOOL_FNS;tr.BOOL_FNS={'flip'}
                try:
                    for t in ('c','rust','go','python'):compare(f'{mut}-{label}-native-{t}',tr.native_results(binary,ir,rs,t,cc,rustc,go),orig,expect)
                finally:tr.BOOL_FNS=prev_bool
        for text in BAD:
            p=root/'bad.c';p.write_text(prior_c.HEAD+text+'\n'+prior_c.TAIL);dest=root/'bad.dur';typed('import-source',p,'--from','c','--out',dest,reject=True);assert not dest.exists();count('refusal')
    return {'binary_sha256':a.sha(binary.read_bytes()),'reference_sha256':a.sha(reference.read_bytes()),'observations':stats,'counts':counts,'proof':False}
if __name__=='__main__':
    p=argparse.ArgumentParser()
    for flag in ('dur','reference','report'):p.add_argument('--'+flag,type=Path,required=True)
    for flag in ('rustc','go'):p.add_argument('--'+flag,required=True)
    p.add_argument('--reference-supports-c-joins',action='store_true');p.add_argument('--cc',default='cc');x=p.parse_args()
    res=qualify(x.dur,x.reference,x.rustc,x.go,x.cc,x.reference_supports_c_joins);x.report.write_text(json.dumps(res,indent=2)+'\n')
