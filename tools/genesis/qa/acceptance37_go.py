#!/usr/bin/env python3
"""Independent Go root conditional assignment witness checks."""
import argparse,itertools,json,sys,tempfile
from pathlib import Path
import acceptance32 as a
import acceptance24 as goqa
from acceptance34 import checked_invoke
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import trinity_ir8 as tr
S='''package main
func choose(a bool,b bool,seed int64) int64 {var x int64=seed;var y int64=3;if a{x^=7;y=21;}else{x&^=7;y+=18;};y+=21;if b{x|=16;}else{x^=5;};return x^y}
func known(a bool) int64 {var x int64=7;if a{x*=3;}else{x=21;};x+=21;return x}
func main() int64{return known(true)}
'''
BAD=[
 'func f(a bool) int64{var x int64=1;if a{x=2;}else{x=3;};x+=1;return x}',
 'func f(a bool) int64{var x int64=1;if a{x=2;}else{x=3;};x/=0;return x}',
 'func f() int64{var x int64=1;if true{x=42;}else{x=9223372036854775807;x+=1;};return x}',
 'func f(a bool) int64{var x int64=1;if a{x=2;}else{};return x}',
 'func f(a bool) int64{var x int64=1;if a{var y int64=2;x=y;}else{x=3;};return x}',
 'func f(a bool) int64{var x int64=1;if a{x=2;}else{x=3;return x;};return x}',
 'func f(a bool,b bool) int64{var x int64=1;if a{if b{x=2;}else{x=3;};}else{x=4;};return x}',
]
def value(row,mut=False):
    if row.name!='choose':return 42
    a,b,x=row.args
    x=x^7 if a else x&~7
    x=x|16 if b else x^(3 if mut else 5)
    return x^42
def qualify(binary,reference,rustc,go,cc,reference_supports_go_conditional=False):
    binary=binary.resolve(strict=True);reference=reference.resolve(strict=True)
    stats={}
    rows=[a.Case('choose',(aa,b,x),0) for aa,b,x in itertools.product((False,True),(False,True),a.EDGES)]+[a.Case('known',(x,),42) for x in (False,True)]+[a.Case('main',(),42)]
    rows=[a.Case(v.name,v.args,value(v)) for v in rows]
    with tempfile.TemporaryDirectory(prefix='dur-phase40-go-join-qa-') as td:
        root=Path(td)
        def typed(*args,exe=binary,reject=False):return checked_invoke([exe,'typed',*args],root,reject=reject)
        for mut in (False,True):
            wd=root/str(mut);wd.mkdir()
            source=S.replace('x^=5;','x^=3;') if mut else S
            p=wd/'original.go';p.write_text(source)
            if not reference_supports_go_conditional:typed('import-source',p,'--from','go',exe=reference,reject=True)
            out=wd/'source.dur';out.write_bytes(typed('import-source',p,'--from','go'))
            ir=wd/'source.durir';ir.write_bytes(typed('ir',out));assert typed('ir',ir)==ir.read_bytes()
            if reference_supports_go_conditional:assert typed('import-source',p,'--from','go',exe=reference)==out.read_bytes() and typed('ir',out,exe=reference)==ir.read_bytes()
            rec=wd/'recovered.dur';typed('recover',ir,'--out',rec);assert a.structural(typed('ir',rec))==a.structural(ir.read_bytes())
            expect=[value(x,mut) for x in rows]
            def cmp(label,values):
                assert values==expect,(label,[(x,y) for x,y in zip(values,expect) if x!=y][:8])
                stats[f'{mut}-{label}']={'tested':len(values),'mismatches':sum(v!=o.result for v,o in zip(values,rows))}
            cmp('original',goqa.native_observations(wd,source,'go',[(r.name,r.args,v) for r,v in zip(rows,expect)],go))
            for label,f in [('source',out),('wire',ir),('recovered',rec)]:cmp(label,[a.value(a.vm(binary,f,row)) for row in rows])
            for t in ('c','rust','go','python'):cmp('native-'+t,tr.native_results(binary,ir,rows,t,cc,rustc,go))
        for text in BAD:
            p=root/'bad.go';p.write_text('package main\n'+text+'\nfunc main() int64{return 0}\n');dest=root/'bad.dur';typed('import-source',p,'--from','go','--out',dest,reject=True);assert not dest.exists()
    return {'binary_sha256':a.sha(binary.read_bytes()),'reference_sha256':a.sha(reference.read_bytes()),'observations':stats,'refusals':len(BAD),'proof':False}
if __name__=='__main__':
    p=argparse.ArgumentParser()
    for flag in ('dur','reference','report'):p.add_argument('--'+flag,type=Path,required=True)
    for flag in ('rustc','go'):p.add_argument('--'+flag,required=True)
    p.add_argument('--cc',default='cc');p.add_argument('--reference-supports-go-conditional',action='store_true');x=p.parse_args()
    res=qualify(x.dur,x.reference,x.rustc,x.go,x.cc,x.reference_supports_go_conditional);x.report.write_text(json.dumps(res,indent=2)+'\n')
