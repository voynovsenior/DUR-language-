#!/usr/bin/env python3
"""Independent linear annotated Python mutation/witness differential."""
import argparse,itertools,json,sys,tempfile
from pathlib import Path
import acceptance32 as a
import acceptance24 as pyqa
from acceptance34 import checked_invoke
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import trinity_ir8 as tr
OPS={'add':'+','sub':'-','mul':'*','div':'//','rem':'%','and':'&','or':'|','xor':'^','shl':'<<','shr':'>>'}
EDGES=(a.MIN,a.MIN+1,-9,-1,0,1,7,a.MAX-1,a.MAX)
def calc(op,x,y):
    # Independent host Python arbitrary precision semantics, plus DUR checked range and truncation agreement.
    if op=='add':v=x+y
    elif op=='sub':v=x-y
    elif op=='mul':v=x*y
    elif op in ('div','rem'):
        if y==0 or (x==a.MIN and y==-1):raise ValueError('invalid quotient')
        q=abs(x)//abs(y)*(-1 if (x<0)!=(y<0) else 1)
        if q!=x//y:raise ValueError('Python floor differs')
        v=x//y if op=='div' else x%y
    elif op in ('shl','shr'):
        if not 0<=y<=63:raise ValueError('invalid shift')
        v=x<<y if op=='shl' else x>>y
    elif op=='and':v=x&y
    elif op=='or':v=x|y
    elif op=='xor':v=x^y
    else:raise ValueError(op)
    if not a.MIN<=v<=a.MAX:raise ValueError('overflow')
    return v
def corpus():
    good=[];bad=[]
    for op in OPS:
        for x,y in itertools.product(EDGES,(-1,0,1,2,7,31,32,63,64,a.MAX) if op in ('shl','shr') else EDGES):
            try:v=calc(op,x,y)
            except ValueError:bad.append((x,y,op));continue
            alt={'add':'sub','div':'rem','shl':'shr','and':'or','xor':'and'}.get(op,op)
            try:w=calc(alt,x,y)
            except ValueError:alt=op;w=v
            good.append((f'f{len(good)}',x,y,op,v,alt,w))
    return good,bad
def source(rows,mut=False):
    return ''.join(f'def {n}() -> int:\n    x: int = {x}\n    y: int = {y}\n    x {OPS[m if mut else o]}= y\n    return x\n\n' for n,x,y,o,v,m,w in rows)+'def main() -> int:\n    return 0\n'
BAD=[
 'def f(a: int) -> int:\n    x: int = a\n    x += 1\n    return x',
 'def f(a: int) -> int:\n    x: int = 42\n    x = a\n    x *= 2\n    return x',
 'def f(a: int) -> int:\n    a = 42\n    return a',
 'def f() -> int:\n    x = 1\n    x = 42\n    return x',
 'def f() -> int:\n    x: int = 1\n    x: int = 42\n    return x',
 'def f() -> int:\n    x: int = 1\n    x = True\n    return x',
 'def f() -> int:\n    x: int = 1\n    if True:\n        x = 42\n    else:\n        x = 0\n    return x',
]
def qualify(binary,reference,rustc,go,cc,reference_supports_mutable_python=False,candidate_supports_python_joins=False,reference_supports_python_joins=False):
    binary=binary.resolve(strict=True);reference=reference.resolve(strict=True);stats={}
    rows,bad=corpus()
    def compare(key,values,original,expected):
        assert len(values)==len(expected)==len(original) and values==expected,(key,[(x,y) for x,y in zip(values,expected) if x!=y][:8])
        entry=stats.setdefault(key,{'tested':0,'mismatches':0,'expected_mismatches':0,'unexpected':[]})
        entry['tested']+=len(values);entry['mismatches']+=sum(x!=y for x,y in zip(values,original));entry['expected_mismatches']+=sum(x!=y for x,y in zip(expected,original))
        assert entry['mismatches']==entry['expected_mismatches']
    with tempfile.TemporaryDirectory(prefix='dur-phase41-python-mutation-qa-') as td:
        root=Path(td)
        def typed(*args,exe=binary,reject=False):return checked_invoke([exe,'typed',*args],root,reject=reject)
        subset=[]
        for op in OPS:
            group=[r for r in rows if r[3]==op];idx={0,len(group)//2,len(group)-1};changed=[i for i,r in enumerate(group) if r[4]!=r[6]]
            if changed:idx.update((changed[0],changed[-1]))
            subset.extend(group[i] for i in sorted(idx))
        for mut in (False,True):
            for i,batch in enumerate([rows[j:j+100] for j in range(0,len(rows),100)]):
                wd=root/f'batch-{mut}-{i}';wd.mkdir();p=wd/'original.py';text=source(batch,mut);p.write_text(text)
                if not reference_supports_mutable_python:typed('import-source',p,'--from','python',exe=reference,reject=True)
                out=wd/'source.dur';out.write_bytes(typed('import-source',p,'--from','python'));ir=wd/'wire.durir';ir.write_bytes(typed('ir',out));assert typed('ir',ir)==ir.read_bytes()
                if reference_supports_mutable_python:assert typed('import-source',p,'--from','python',exe=reference)==out.read_bytes() and typed('ir',out,exe=reference)==ir.read_bytes()
                rec=wd/'recovered.dur';typed('recover',ir,'--out',rec);assert a.structural(typed('ir',rec))==a.structural(ir.read_bytes())
                orig=[r[4] for r in batch];expect=[r[6] if mut else r[4] for r in batch];cases=[a.Case(r[0],(),v) for r,v in zip(batch,expect)]
                compare(f'{mut}-original',pyqa.native_observations(wd,text,'python',[(r.name,r.args,r.result) for r in cases],go),orig,expect)
                for label,file in [('source',out),('wire',ir),('recovered',rec)]:compare(f'{mut}-{label}',[a.value(a.vm(binary,file,r)) for r in cases],orig,expect)
            wd=root/f'export-{mut}';wd.mkdir();p=wd/'original.py';p.write_text(source(subset,mut));out=wd/'source.dur';out.write_bytes(typed('import-source',p,'--from','python'));ir=wd/'wire.durir';ir.write_bytes(typed('ir',out));orig=[r[4] for r in subset];expect=[r[6] if mut else r[4] for r in subset]
            cases=[a.Case(r[0],(),v) for r,v in zip(subset,expect)]
            for t in ('c','rust','go','python'):compare(f'{mut}-native-{t}',tr.native_results(binary,ir,cases,t,cc,rustc,go),orig,expect)
        # Dynamic witness loss/reestablishment, original Python and exact scalar IR.
        chain='''def f(a: int,b: int) -> int:
    x: int = a
    x ^= b
    old: int = x
    x = 20
    x += 22
    return x ^ old

def main() -> int:
    return f(0,0)
'''
        wd=root/'chain';wd.mkdir();p=wd/'original.py';p.write_text(chain);out=wd/'source.dur';out.write_bytes(typed('import-source',p,'--from','python'));ir=wd/'wire.durir';ir.write_bytes(typed('ir',out));rec=wd/'recovered.dur';typed('recover',ir,'--out',rec);assert a.structural(typed('ir',rec))==a.structural(ir.read_bytes())
        if reference_supports_mutable_python:assert typed('import-source',p,'--from','python',exe=reference)==out.read_bytes() and typed('ir',out,exe=reference)==ir.read_bytes()
        cases=[a.Case('f',(x,y),42^(x^y)) for x,y in itertools.product(EDGES,repeat=2)]+[a.Case('main',(),42)]
        exp=[r.result for r in cases]
        compare('chain-original',pyqa.native_observations(wd,chain,'python',[(r.name,r.args,r.result) for r in cases],go),exp,exp)
        for label,file in [('source',out),('wire',ir),('recovered',rec)]:compare('chain-'+label,[a.value(a.vm(binary,file,r)) for r in cases],exp,exp)
        badfile=root/'bad.py';dest=root/'bad.dur'
        for x,y,op in bad:
            text=source([('f',x,y,op,0,op,0)]);badfile.write_text(text);typed('import-source',badfile,'--from','python','--out',dest,reject=True);assert badfile.read_text()==text and not dest.exists()
        for text in BAD:
            full=text+'\n\ndef main() -> int:\n    return 0\n';badfile.write_text(full)
            if candidate_supports_python_joins and text==BAD[-1]:
                wd=root/'admitted-join';wd.mkdir();current=typed('import-source',badfile,'--from','python');out=wd/'source.dur';out.write_bytes(current);ir=wd/'wire.durir';ir.write_bytes(typed('ir',out));rec=wd/'recovered.dur';typed('recover',ir,'--out',rec);assert typed('ir',ir)==ir.read_bytes() and a.structural(typed('ir',rec))==a.structural(ir.read_bytes())
                if reference_supports_python_joins:assert typed('import-source',badfile,'--from','python',exe=reference)==current and typed('ir',out,exe=reference)==ir.read_bytes()
                else:typed('import-source',badfile,'--from','python',exe=reference,reject=True)
                row=a.Case('f',(),42)
                compare('admitted-join-original',pyqa.native_observations(wd,full,'python',[('f',(),42)],go),[42],[42])
                for label,file in [('source',out),('wire',ir),('recovered',rec)]:compare('admitted-join-'+label,[a.value(a.vm(binary,file,row))],[42],[42])
                for target in ('c','rust','go','python'):compare('admitted-join-native-'+target,tr.native_results(binary,ir,[row],target,cc,rustc,go),[42],[42])
            else:typed('import-source',badfile,'--from','python','--out',dest,reject=True);assert not dest.exists()
    return {'binary_sha256':a.sha(binary.read_bytes()),'reference_sha256':a.sha(reference.read_bytes()),'observations':stats,'refusals':len(bad)+len(BAD)-int(candidate_supports_python_joins),'proof':False}
if __name__=='__main__':
    p=argparse.ArgumentParser()
    for flag in ('dur','reference','report'):p.add_argument('--'+flag,type=Path,required=True)
    for flag in ('rustc','go'):p.add_argument('--'+flag,required=True)
    p.add_argument('--cc',default='cc');p.add_argument('--reference-supports-mutable-python',action='store_true');p.add_argument('--candidate-supports-python-joins',action='store_true');p.add_argument('--reference-supports-python-joins',action='store_true');x=p.parse_args()
    res=qualify(x.dur,x.reference,x.rustc,x.go,x.cc,x.reference_supports_mutable_python,x.candidate_supports_python_joins,x.reference_supports_python_joins);x.report.write_text(json.dumps(res,indent=2)+'\n')
