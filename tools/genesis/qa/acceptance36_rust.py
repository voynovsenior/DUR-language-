#!/usr/bin/env python3
"""Independent finite Rust conditional assignment join checks."""
import argparse,itertools,json,sys,tempfile
from pathlib import Path
import acceptance32 as a
import acceptance34_rust as r
from acceptance34 import checked_invoke
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import trinity_ir8 as tr
S='''fn choose(a:bool,b:bool,seed:i64)->i64 {let mut x:i64=seed;let mut y:i64=3i64;if a{x^=7i64;y=21i64;}else{x&=-8i64;y+=18i64;};y+=21i64;if b{x|=16i64;}else{x^=5i64;}x^y}
fn known(a:bool)->i64 {let mut x:i64=7i64;if a{x*=3i64;}else{x=21i64;}x+=21i64;x}
fn main()->i64{known(true)}
'''
BAD=[
 'fn f(a:bool)->i64{let mut x:i64=1i64;if a{x=2i64;}else{x=3i64;}x+=1i64;x}',
 'fn f(a:bool)->i64{let mut x:i64=1i64;if a{x=2i64;}else{x=3i64;}x/=0i64;x}',
 'fn f()->i64{let mut x:i64=1i64;if true{x=42i64;}else{x=9223372036854775807i64;x+=1i64;}x}',
 'fn f(a:bool)->i64{let mut x:i64=1i64;if a{x=2i64;}else{}x}',
 'fn f(a:bool)->i64{let mut x:i64=1i64;if a{let y:i64=2i64;x=y;}else{x=3i64;}x}',
 'fn f(a:bool)->i64{let mut x:i64=1i64;if a{x=2i64;}else{x=3i64;x}x}',
 'fn f(a:bool,b:bool)->i64{let mut x:i64=1i64;if a{if b{x=2i64;}else{x=3i64;}}else{x=4i64;}x}',
]
def value(row,mut=False):
    if row.name!='choose':return 42
    a,b,x=row.args
    x=x^7 if a else x&-8
    x=x|16 if b else x^(3 if mut else 5)
    return x^42
def qualify(binary,reference,rustc,go,cc,reference_supports_rust_conditional=False):
    binary=binary.resolve(strict=True);reference=reference.resolve(strict=True)
    stats={}
    rows=[a.Case('choose',(aa,b,x),0) for aa,b,x in itertools.product((False,True),(False,True),a.EDGES)]+[a.Case('known',(x,),42) for x in (False,True)]+[a.Case('main',(),42)]
    rows=[a.Case(v.name,v.args,value(v)) for v in rows]
    with tempfile.TemporaryDirectory(prefix='dur-phase39-rust-join-qa-') as td:
        root=Path(td)
        def typed(*args,exe=binary,reject=False):return checked_invoke([exe,'typed',*args],root,reject=reject)
        for mut in (False,True):
            wd=root/str(mut);wd.mkdir()
            source=S.replace('x^=5i64;','x^=3i64;') if mut else S
            p=wd/'original.rs';p.write_text(source)
            if not reference_supports_rust_conditional:typed('import-source',p,'--from','rust',exe=reference,reject=True)
            out=wd/'source.dur';out.write_bytes(typed('import-source',p,'--from','rust'))
            ir=wd/'source.durir';ir.write_bytes(typed('ir',out));assert typed('ir',ir)==ir.read_bytes()
            if reference_supports_rust_conditional:assert typed('import-source',p,'--from','rust',exe=reference)==out.read_bytes() and typed('ir',out,exe=reference)==ir.read_bytes()
            rec=wd/'recovered.dur';typed('recover',ir,'--out',rec);assert a.structural(typed('ir',rec))==a.structural(ir.read_bytes())
            expect=[value(x,mut) for x in rows]
            def cmp(label,values):
                assert values==expect,(label,[(x,y) for x,y in zip(values,expect) if x!=y][:8])
                stats[f'{mut}-{label}']={'tested':len(values),'mismatches':sum(v!=o.result for v,o in zip(values,rows))}
            for checks in ('yes','no'):cmp('original-'+checks,r.native(wd,source,rows,rustc,checks))
            for label,f in [('source',out),('wire',ir),('recovered',rec)]:cmp(label,[a.value(a.vm(binary,f,row)) for row in rows])
            for t in ('c','rust','go','python'):cmp('native-'+t,tr.native_results(binary,ir,rows,t,cc,rustc,go))
        for text in BAD:
            p=root/'bad.rs';p.write_text(text+'\nfn main()->i64{0i64}\n');dest=root/'bad.dur';typed('import-source',p,'--from','rust','--out',dest,reject=True);assert not dest.exists()
    return {'binary_sha256':a.sha(binary.read_bytes()),'reference_sha256':a.sha(reference.read_bytes()),'observations':stats,'refusals':len(BAD),'proof':False}
if __name__=='__main__':
    p=argparse.ArgumentParser()
    for flag in ('dur','reference','report'):p.add_argument('--'+flag,type=Path,required=True)
    for flag in ('rustc','go'):p.add_argument('--'+flag,required=True)
    p.add_argument('--cc',default='cc');p.add_argument('--reference-supports-rust-conditional',action='store_true');x=p.parse_args()
    res=qualify(x.dur,x.reference,x.rustc,x.go,x.cc,x.reference_supports_rust_conditional);x.report.write_text(json.dumps(res,indent=2)+'\n')
