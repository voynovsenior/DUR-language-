#!/usr/bin/env python3
"""Independent Python conditional scalar root writes, finite differential."""
import argparse,itertools,json,sys,tempfile
from pathlib import Path
import acceptance32 as a
import acceptance24 as pyqa
import acceptance38_python as prior_py
from acceptance34 import checked_invoke
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import trinity_ir8 as tr
S='''def choose(a: bool, b: bool, seed: int) -> int:
    x: int = seed
    y: int = 3
    if a:
        x ^= 7
        y = 21
    else:
        x &= -8
        y += 18
    y += 21
    if b:
        x |= 16
    else:
        x ^= 5
    return x ^ y

def known(a: bool) -> int:
    x: int = -7
    if a:
        x += 1
        x //= 3
    else:
        x = -2
    x *= -21
    return x

def reset(a: bool, seed: int) -> int:
    x: int = 42
    if a:
        x = seed
    else:
        x = 7
    old: int = x
    x = 40
    x += 2
    return x ^ old

def flip(a: bool, b: bool) -> bool:
    x: bool = a
    if b:
        x = not x
    else:
        x = False
    return x

def main() -> int:
    return known(True)
'''
THREE='''def choose(a: bool,b: bool,c: bool,seed: int) -> int:
    x: int = seed
    if a:
        x ^= 3
    else:
        x &= 15
    if b:
        x |= 32
    else:
        x ^= 9
    if c:
        x &= -2
    else:
        x ^= 1
    return x

def main() -> int:
    return choose(True, True, True, 8)
'''
BAD=[
 'def f(a: bool) -> int:\n    x: int = 1\n    if a:\n        x = 2\n    else:\n        x = 3\n    x += 1\n    return x',
 'def f(a: bool) -> int:\n    x: int = 1\n    if a:\n        x = 2\n    else:\n        x = 3\n    x //= 0\n    return x',
 'def f() -> int:\n    x: int = 42\n    if True:\n        x = 42\n    else:\n        x = 9223372036854775807\n        x += 1\n    return x',
 'def f() -> int:\n    x: int = -7\n    if True:\n        x = 42\n    else:\n        x //= 3\n    return x',
 'def f(a: bool) -> int:\n    x: int = 1\n    if a:\n        x = 2\n    return x',
 'def f(a: bool) -> int:\n    x: int = 1\n    if a:\n        y: int = 2\n        x = y\n    else:\n        x = 3\n    return x',
 'def f(a: bool) -> int:\n    x: int = 1\n    if a:\n        x = 2\n    else:\n        x = 3\n        return x\n    return x',
 'def f(a: bool,b: bool) -> int:\n    x: int = 1\n    if a:\n        if b:\n            x = 2\n        else:\n            x = 3\n    else:\n        x = 4\n    return x',
 'def f(a: bool, x: int) -> int:\n    if a:\n        x = 2\n    else:\n        x = 3\n    return x',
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
def qualify(binary,reference,rustc,go,cc,reference_supports_python_joins=False):
    binary=binary.resolve(strict=True);reference=reference.resolve(strict=True);stats={};counts={}
    def count(k):counts[k]=counts.get(k,0)+1
    def compare(key,values,original,expected):
        assert len(values)==len(expected)==len(original) and all(a.same(x,y) for x,y in zip(values,expected)),(key,[(x,y) for x,y in zip(values,expected) if not a.same(x,y)][:8])
        entry=stats.setdefault(key,{'tested':0,'mismatches':0,'expected_mismatches':0,'unexpected':[]})
        entry['tested']+=len(values);entry['mismatches']+=sum(not a.same(x,y) for x,y in zip(values,original));entry['expected_mismatches']+=sum(not a.same(x,y) for x,y in zip(expected,original))
        assert entry['mismatches']==entry['expected_mismatches']
    ed=prior_py.EDGES
    rows=[a.Case('choose',(aa,b,x),0) for aa,b,x in itertools.product((False,True),(False,True),ed)]+[a.Case('known',(x,),42) for x in (False,True)]+[a.Case('reset',(b,x),0) for b,x in itertools.product((False,True),ed)]+[a.Case('flip',(aa,b),False) for aa,b in itertools.product((False,True),repeat=2)]+[a.Case('main',(),42)]
    rows=[a.Case(v.name,v.args,oracle(v)) for v in rows]
    rows3=[a.Case('choose',(aa,b,cc,x),0) for aa,b,cc,x in itertools.product((False,True),(False,True),(False,True),ed)]+[a.Case('main',(),0)]
    rows3=[a.Case(v.name,v.args,oracle3(v)) for v in rows3]
    with tempfile.TemporaryDirectory(prefix='dur-phase43-python-join-qa-') as td:
        root=Path(td)
        def typed(*args,exe=binary,reject=False):return checked_invoke([exe,'typed',*args],root,reject=reject)
        previous=root/'prior.py'
        corpus,_=prior_py.corpus()
        for batch in (corpus[:45],corpus[-45:]):
            previous.write_text(prior_py.source(batch))
            now=typed('import-source',previous,'--from','python');assert now==typed('import-source',previous,'--from','python',exe=reference);count('exact-prior-source')
            p=root/'prior.dur';p.write_bytes(now);assert typed('ir',p)==typed('ir',p,exe=reference);count('exact-prior-wire')
        for label,program,rs,calc,old,new in [('two',S,rows,oracle,'x ^= 5','x ^= 3'),('three',THREE,rows3,oracle3,'x ^= 9','x ^= 5')]:
            for mut in (False,True):
                wd=root/f'{label}-{mut}';wd.mkdir()
                text=program.replace(old,new) if mut else program
                p=wd/'original.py';p.write_text(text)
                if not reference_supports_python_joins:
                    typed('import-source',p,'--from','python',exe=reference,reject=True);count('prior-join-refusal')
                out=wd/'source.dur';out.write_bytes(typed('import-source',p,'--from','python'))
                ir=wd/'source.durir';ir.write_bytes(typed('ir',out));assert typed('ir',ir)==ir.read_bytes()
                if reference_supports_python_joins:
                    assert out.read_bytes()==typed('import-source',p,'--from','python',exe=reference);count('exact-prior-join-source')
                    assert ir.read_bytes()==typed('ir',out,exe=reference);count('exact-prior-join-wire')
                rec=wd/'recovered.dur';typed('recover',ir,'--out',rec);assert a.structural(typed('ir',rec))==a.structural(ir.read_bytes());count('recovery')
                expect=[calc(x,mut) for x in rs];orig=[x.result for x in rs]
                native=pyqa.native_observations(wd,text,'python',[(r.name,r.args,v) for r,v in zip(rs,expect)],go)
                compare(f'{mut}-{label}-original',native,orig,expect)
                for route,f in [('source',out),('wire',ir),('recovered',rec)]:compare(f'{mut}-{label}-{route}',[a.value(a.vm(binary,f,row)) for row in rs],orig,expect)
                prev_bool=tr.BOOL_FNS;tr.BOOL_FNS={'flip'}
                try:
                    for t in ('c','rust','go','python'):compare(f'{mut}-{label}-native-{t}',tr.native_results(binary,ir,rs,t,cc,rustc,go),orig,expect)
                finally:tr.BOOL_FNS=prev_bool
        for text in BAD:
            p=root/'bad.py';p.write_text(text+'\n\ndef main() -> int:\n    return 0\n');dest=root/'bad.dur';typed('import-source',p,'--from','python','--out',dest,reject=True);assert not dest.exists();count('refusal')
    return {'binary_sha256':a.sha(binary.read_bytes()),'reference_sha256':a.sha(reference.read_bytes()),'observations':stats,'counts':counts,'proof':False}
if __name__=='__main__':
    p=argparse.ArgumentParser()
    for flag in ('dur','reference','report'):p.add_argument('--'+flag,type=Path,required=True)
    for flag in ('rustc','go'):p.add_argument('--'+flag,required=True)
    p.add_argument('--cc',default='cc');p.add_argument('--reference-supports-python-joins',action='store_true');x=p.parse_args()
    res=qualify(x.dur,x.reference,x.rustc,x.go,x.cc,x.reference_supports_python_joins);x.report.write_text(json.dumps(res,indent=2)+'\n')
