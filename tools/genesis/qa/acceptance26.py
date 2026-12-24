#!/usr/bin/env python3
"""Independent mixed typed Go importer differential; finite qualification, not proof."""
from __future__ import annotations

import argparse
import collections
from dataclasses import dataclass
import hashlib
import itertools
import json
from pathlib import Path
import subprocess
import sys
import tempfile

MIN = -(1 << 63)
MAX = (1 << 63) - 1
BOOL = (False, True)
EDGES = (MIN, MIN+1, -2, -1, 0, 1, 2, MAX-1, MAX)

GO='''package main

func invert(a int64) int64 { return ^a }
func mask(a int64, b int64) int64 { return a & b }
func clearbits(a int64, b int64) int64 { return a &^ b }
func bitmix(a int64, b int64, c int64) int64 { return a | b ^ ^c & b }
func clearcompose(a int64, b int64, c int64) int64 { return a | b ^ c &^ a }
func eq(a int64, b int64) bool { return a == b }
func neq(a int64, b int64) bool { return a != b }
func lt(a int64, b int64) bool { return a < b }
func le(a int64, b int64) bool { return a <= b }
func gt(a int64, b int64) bool { return a > b }
func ge(a int64, b int64) bool { return a >= b }
func selectmask(a int64, b int64, flag bool) int64 {
    var x int64 = a ^ b
    var y bool = lt(a, b)
    if flag && y {
        return x
    } else {
        return invert(x)
    }
}
func gate(a int64, b int64, flag bool) bool { return flag && mask(a, b) != 0 }
func alt(a int64, b int64, flag bool) bool { return !(flag || a >= b) }
func precedence(a int64, b int64, c int64) bool { return a | b ^ c & a < b || a == c }
func constants() int64 { return (2 + 3) * -7 - 1 }
func literalprec() int64 { return 1 + 2 * 3 | 4 ^ 5 }
func minlit() int64 { return -9223372036854775808 }
func maxlit() int64 { return 9223372036854775807 }
func pluslit() int64 { return +42 }
func edges(flag bool) int64 { if flag { return -9223372036854775808 + 1 } else { return 9223372036854775807 - 1 } }
func main() int64 { return selectmask(1, 3, true) }
'''

@dataclass(frozen=True)
class Case:
    name:str
    args:tuple
    result:int|bool|str


def same(a,b):return type(a) is type(b) and a==b

def sha(data):return hashlib.sha256(data).hexdigest()

def structural(raw):return [b' '.join(x.split()[:2]+x.split()[4:]) if x.startswith(b'fn ') else x for x in raw.splitlines()]


def oracle(name,args,mutant=False):
    if name=='invert':return -args[0]-1
    if name=='mask':return args[0]|args[1] if mutant else args[0]&args[1]
    if name=='clearbits':return args[0]&(-args[1]-1)
    # Go | and ^ are same precedence and LEFT associative, unlike Python.
    if name=='bitmix':a,b,c=args;return (a|b)^((-c-1)&b)
    if name=='clearcompose':a,b,c=args;return (a|b)^(c&(-a-1))
    if name=='eq':return args[0]==args[1]
    if name=='neq':return args[0]!=args[1]
    if name=='lt':return args[0]<args[1]
    if name=='le':return args[0]<=args[1]
    if name=='gt':return args[0]>args[1]
    if name=='ge':return args[0]>=args[1]
    if name=='selectmask':a,b,f=args;x=a^b;return x if f and a<b else -x-1
    if name=='gate':a,b,f=args;return f and oracle('mask',(a,b),mutant)!=0
    if name=='alt':a,b,f=args;return not(f or a>=b)
    if name=='precedence':a,b,c=args;return ((a|b)^(c&a))<b or a==c
    if name=='constants':return -36
    if name=='literalprec':return ((1+2*3)|4)^5
    if name=='minlit':return MIN
    if name=='maxlit':return MAX
    if name=='pluslit':return 42
    if name=='edges':return MIN+1 if args[0] else MAX-1
    if name=='main':return 2
    raise ValueError(name)


def cases():
    sigs={'invert':(EDGES,), 'mask':(EDGES,EDGES),'clearbits':(EDGES,EDGES),
          'bitmix':(EDGES,)*3,'clearcompose':(EDGES,)*3,
          'eq':(EDGES,EDGES),'neq':(EDGES,EDGES),'lt':(EDGES,EDGES),'le':(EDGES,EDGES),
          'gt':(EDGES,EDGES),'ge':(EDGES,EDGES),'selectmask':(EDGES,EDGES,BOOL),
          'gate':(EDGES,EDGES,BOOL),'alt':(EDGES,EDGES,BOOL),'precedence':(EDGES,)*3,
          'constants':(),'literalprec':(),'minlit':(),'maxlit':(),'pluslit':(),'edges':(BOOL,),'main':()}
    return [Case(n,a,oracle(n,a)) for n,ds in sigs.items() for a in itertools.product(*ds)]


def mutated(source):
    marker='return a & b'
    if source.count(marker)!=1:raise ValueError('mutation marker absent')
    return source.replace(marker,'return a | b',1)


def representative(rows):
    result=[]
    for name in dict.fromkeys(r.name for r in rows):
        group=[r for r in rows if r.name==name]
        indices={0,len(group)//2,len(group)-1}
        changed=[i for i,r in enumerate(group) if not same(r.result,oracle(name,r.args,True))]
        if changed:indices.update((changed[0],changed[-1]))
        result.extend(group[i] for i in sorted(indices))
    return result


def invoke(argv,cwd,*,reject=False):
    p=subprocess.run([str(x) for x in argv],cwd=cwd,capture_output=True,timeout=180)
    if reject:
        if p.returncode==0 or p.stdout or not p.stderr:raise AssertionError(f'not clean refusal: {argv} {p.returncode} {p.stdout[:200]!r} {p.stderr[:500]!r}')
        return p.stderr
    if p.returncode or p.stderr:raise AssertionError(f'{argv}: {p.returncode} {p.stdout[:200]!r} {p.stderr[:1000]!r}')
    return p.stdout


def value(report):
    if report.get('profile')!='genesis-typed-vm-v1' or report.get('outcome')!='returned':raise ValueError(f'not returned VM {report}')
    cell=report['value']
    if set(cell)=={'bool'} and type(cell['bool']) is bool:return cell['bool']
    if set(cell)=={'int'} and type(cell['int']) is str:
        n=int(cell['int'])
        if MIN<=n<=MAX and str(n)==cell['int']:return n
    raise ValueError(f'invalid typed cell {cell!r}')


def vm(binary,path,row,trace=0):
    flags=['--function',row.name,'--trace',str(trace)]
    for a in row.args:flags.extend(['--arg',str(a).lower()])
    return value(json.loads(invoke([binary,'typed','run',path,*flags],path.parent)))

GO_BAD=[
 ('wrap_add','func f(a int64) int64 { return a + 1 }'),
 ('wrap_sub','func f(a int64) int64 { return a - 1 }'),
 ('wrap_mul','func f(a int64) int64 { return a * 2 }'),
 ('dynamic_neutral_add','func f(a int64) int64 { return a + 0 }'),
 ('dynamic_neutral_mul','func f(a int64) int64 { return a * 1 }'),
 ('dynamic_negate','func f(a int64) int64 { return -a }'),
 ('dynamic_unary_plus','func f(a int64) int64 { return +a }'),
 ('call_arithmetic','func id(a int64) int64 { return a }; func f(a int64) int64 { return id(a)+1 }'),
 ('dynamic_div','func f(a int64,b int64) int64 { return a / b }'),
 ('dynamic_rem','func f(a int64,b int64) int64 { return a % b }'),
 ('literal_div','func f(a int64) int64 { return 2 / 1 }'),
 ('literal_rem','func f(a int64) int64 { return 2 % 1 }'),
 ('dynamic_shl','func f(a int64,b int64) int64 { return a << b }'),
 ('dynamic_shr','func f(a int64,b int64) int64 { return a >> b }'),
 ('literal_shl','func f(a int64) int64 { return 1 << 2 }'),
 ('literal_shr','func f(a int64) int64 { return 2 >> 1 }'),
 ('literal_overflow','func f(a int64) int64 { return 9223372036854775807+1 }'),
 ('literal_underflow','func f(a int64) int64 { return -9223372036854775808-1 }'),
 ('intermediate_overflow','func f(a int64) int64 { return 0*(9223372036854775807+1) }'),
 ('literal_mul_overflow','func f(a int64) int64 { return 9223372036854775807*2 }'),
 ('literal_min_negate','func f(a int64) int64 { return -(-9223372036854775808) }'),
 ('literal_oversize','func f(a int64) int64 { return 9223372036854775808 }'),
 ('invalid_source_type','func f(a int) int { return a }'),
 ('unsigned_type','func f(a uint64) uint64 { return a }'),
 ('conversion','func f(a int64) int64 { return int64(a) }'),
 ('mixed_equality','func f(a int64,b bool) bool { return a==b }'),
 ('bool_order','func f(a bool,b bool) bool { return a<b }'),
 ('bool_bitwise','func f(a bool,b bool) bool { return a&b }'),
 ('mixed_bitclear','func f(a int64,b bool) int64 { return a&^b }'),
 ('bool_unary_xor','func f(a bool) bool { return ^a }'),
 ('int_not','func f(a int64) bool { return !a }'),
 ('int_truthiness','func f(a int64) bool { if a {return true}else{return false} }'),
 ('int_lazy','func f(a int64,b bool) bool { return a&&b }'),
 ('lazy_local','func f(a int64,b int64) bool { var x bool=a<b&&b!=0; return x }'),
 ('lazy_eq','func f(a int64,b int64) bool { return (a<b&&b!=0)==true }'),
 ('lazy_arg','func id(a bool) bool {return a}; func f(a int64,b int64) bool {return id(a<b&&b!=0)}'),
 ('wrong_call_type','func id(a int64) int64 {return a}; func f(a bool) int64 {return id(a)}'),
 ('recursive','func f(a int64) int64 { return f(a) }'),
 ('unknown_even_skipped','func f(a int64) bool { return false&&missing(a) }'),
 ('forward_call','func f(a int64) int64 {return g(a)}; func g(a int64) int64 {return a}'),
 ('assignment','func f(a int64) int64 { a=1;return a }'),
 ('bitwise_assignment','func f(a int64) int64 { a&=1;return a }'),
 ('untyped_local','func f(a int64) int64 { var x=a; return x }'),
 ('local_shadow','func f(a int64) int64 { var a int64=1; return a }'),
 ('chained_compare','func f(a int64,b int64,c int64) bool { return a<b<c }'),
 ('else_after_LF','func f(a int64,b int64) int64 {if a<b{return a}\nelse{return b}}'),
 ('return_LF','func f(a int64) int64 {return\na}'),
 ('comment','// comment\nfunc f(a int64) int64 {return a}'),
 ('import','import "fmt"\nfunc f(a int64) int64 {return a}'),
]


def qualify(binary,reference,cc='cc',rustc='rustc',go=None,skip_reexports=False,reference_supports_mixed_go=False,candidate_supports_static_go=False,reference_supports_static_go=False):
    binary=binary.resolve(strict=True);reference=reference.resolve(strict=True)
    if not go:raise ValueError('Go compiler required for native original source')
    if reference_supports_static_go and not candidate_supports_static_go:raise ValueError('reference static Go requires candidate static Go mode')
    counts=collections.Counter();observations={};rows=cases();subset=representative(rows)
    def check(ok,category,detail):
        if not ok:raise AssertionError(f'{category}: {detail}')
        counts[category]+=1
    with tempfile.TemporaryDirectory(prefix='dur-ir8-mixed-go-') as tmp:
        root=Path(tmp)
        def run(*args,exe=binary,reject=False):return invoke([exe,*args],root,reject=reject)
        def typed(*args,exe=binary,reject=False):return run('typed',*args,exe=exe,reject=reject)
        baseline=root/'baseline.go';baseline.write_text(GO,encoding='ascii')
        if reference_supports_mixed_go:
            # Explicit historical mode: Phase30's predecessor already admits
            # mixed Go. Compare exact source & artifact bytes, never fall back.
            previous=typed('import-source',baseline,'--from','go',exe=reference)
            current=typed('import-source',baseline,'--from','go')
            check(previous==current,'baseline','previous mixed Go source exact')
            prior_dur=root/'previous-mixed-go.dur';prior_dur.write_bytes(current)
            for args in [('ir',prior_dur),('run',prior_dur),*[('convert',prior_dur,'--to',x) for x in ('c','rust','python','go')]]:
                check(typed(*args)==typed(*args,exe=reference),'baseline','previous mixed Go exact '+args[0])
        else:
            typed('import-source',baseline,'--from','go',exe=reference,reject=True);check(True,'baseline','prior typed Go importer refused mixed source')
        # Prior pure Bool Go and mixed Python import must produce byte-identical
        # DUR source, wire, VM and Morph outputs; no capability flag can fake it.
        import acceptance24 as oldqa
        import acceptance25 as mixedqa
        for lang,text in [('go',oldqa.GO),('python',mixedqa.PYTHON)]:
            foreign=root/('previous.go' if lang=='go' else 'previous.py');foreign.write_text(text,encoding='ascii')
            previous=typed('import-source',foreign,'--from',lang,exe=reference);current=typed('import-source',foreign,'--from',lang)
            check(previous==current,'old-import',lang);src=root/('previous-'+lang+'.dur');src.write_bytes(current)
            for args in [('ir',src),('run',src),*[('convert',src,'--to',x) for x in ('c','rust','python','go')]]:
                check(typed(*args)==typed(*args,exe=reference),'old-bytes',(lang,args[0]))
        oldgen=root/'previous-generic.dur';oldgen.write_text(mixedqa.GENERIC,encoding='ascii')
        for args in [('ir',oldgen),('run',oldgen),*[('convert',oldgen,'--to',x) for x in ('c','rust','python','go')]]:
            check(typed(*args)==typed(*args,exe=reference),'old-generic',args[0])
        def compare(route,name,vals,selected,mutation):
            orig=[r.result for r in selected];expect=[oracle(r.name,r.args,mutation) for r in selected]
            desired={i for i,(a,b) in enumerate(zip(orig,expect)) if not same(a,b)}
            diff={i for i,(a,b) in enumerate(zip(orig,vals)) if not same(a,b)}
            wrong={i for i,(a,b) in enumerate(zip(expect,vals)) if not same(a,b)}
            check(len(vals)==len(selected) and diff==desired and not wrong,'equivalence',(name,sorted(wrong)[:10],sorted(diff^desired)[:10]))
            route[name]={'tested':len(vals),'expected_mismatches':len(desired),'mismatches':len(diff),'unexpected':[]}
        for mutation in (False,True):
            wd=root/('mutant' if mutation else 'positive');wd.mkdir()
            source=mutated(GO) if mutation else GO;foreign=wd/'original.go';foreign.write_text(source,encoding='ascii');before=foreign.read_bytes()
            imported=wd/'imported.dur';emitted=typed('import-source',foreign,'--from','go');typed('import-source',foreign,'--from','go','--out',imported)
            check(imported.read_bytes()==emitted and foreign.read_bytes()==before,'import','same source/output bytes')
            typed('import-source',foreign,'--from','go','--out',imported,reject=True);check(imported.read_bytes()==emitted,'import','no overwrite')
            ir=wd/'source.durir';ir.write_bytes(typed('ir',imported))
            check(ir.read_bytes().startswith(b'DURIR 8 i64-bool-checked\n') and typed('ir',ir)==ir.read_bytes(),'wire','canonical typed wire')
            restored=wd/'restored.dur';typed('recover',ir,'--out',restored)
            check(structural(typed('ir',restored))==structural(ir.read_bytes()),'recovery','exact IR8 structure ignoring source spans')
            route={}
            # Native Go original source adapter preserves function bodies/types;
            # entrypoint rename is necessary because hosted main cannot return i64.
            native=oldqa.native_observations(wd,source,'go',[(r.name,r.args,r.result) for r in rows],go)
            compare(route,'native_original_go',native,rows,mutation)
            for path,name in [(imported,'vm_source'),(ir,'vm_ir'),(restored,'vm_recovered')]:
                compare(route,name,[vm(binary,path,row) for row in rows],rows,mutation)
            if not skip_reexports:
                # Transport/compilation adapters already qualified in Phase24.
                # Input oracle and selected representative corpus are independent.
                sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
                import trinity_ir8 as tr
                original_fns=tr.BOOL_FNS;tr.BOOL_FNS={r.name for r in rows if type(r.result) is bool}
                try:
                    for target in ('c','rust','python','go'):
                        compare(route,'native_reexport_'+target,tr.native_results(binary,ir,subset,target,cc,rustc,go),subset,mutation)
                finally:tr.BOOL_FNS=original_fns
            observations[wd.name]=route
        bad=root/'bad.go';dest=root/'bad.dur'
        newly_admitted={'literal_div':2,'literal_rem':0,'literal_shl':4,'literal_shr':1}
        staticroot=root/'new-static-go';staticroot.mkdir()
        for name,body in GO_BAD:
            source='package main\n'+body+'\nfunc main() int64 { return 0 }\n';bad.write_text(source,encoding='ascii')
            if candidate_supports_static_go and name in newly_admitted:
                current=typed('import-source',bad,'--from','go')
                src=staticroot/(name+'.dur');src.write_bytes(current)
                if reference_supports_static_go:
                    check(current==typed('import-source',bad,'--from','go',exe=reference),'static-baseline','previous static source exact '+name)
                    for args in [('ir',src),('run',src),*[('convert',src,'--to',x) for x in ('c','rust','python','go')]]:
                        check(typed(*args)==typed(*args,exe=reference),'static-baseline','previous static exact '+args[0])
                else:
                    typed('import-source',bad,'--from','go',exe=reference,reject=True);check(True,'static-baseline','previous refusal '+name)
                ir=staticroot/(name+'.durir');ir.write_bytes(typed('ir',src));restored=staticroot/(name+'-restored.dur');typed('recover',ir,'--out',restored)
                check(structural(typed('ir',restored))==structural(ir.read_bytes()),'static-admitted','canonical recovery '+name)
                case=Case('f',(7,),newly_admitted[name]);native=oldqa.native_observations(staticroot,source,'go',[(case.name,case.args,case.result)],go)
                check(all(same(v,case.result) for v in [native[0],*(vm(binary,p,case) for p in (src,ir,restored))]),'static-admitted','actual native and three VM routes '+name)
            else:
                typed('import-source',bad,'--from','go','--out',dest,reject=True)
                check(not dest.exists() and bad.read_text()==source,'refusal',name)
        # Include explicit legal Go constant intermediate overflow patterns whose
        # eventual result would fit, but which are not sound checked DUR source.
        # Rejected samples are never compiled/executed.
        for name,expr in [('overflow_cancel','(9223372036854775807+1)-1'),
                          ('underflow_cancel','(-9223372036854775808-1)+1'),
                          ('unrepresentable_leaf','9223372036854775808-1')]:
            source=f'package main\nfunc main() int64 {{ return {expr} }}\n';bad.write_text(source,encoding='ascii')
            typed('import-source',bad,'--from','go','--out',dest,reject=True);check(not dest.exists(),'intermediate-refusal',name)
    return {'binary_sha256':sha(binary.read_bytes()),'reference_sha256':sha(reference.read_bytes()),
            'counts':dict(counts),'vectors':len(rows),'reexport_vectors':len(subset),'observations':observations,'proof':False}


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--dur',type=Path,required=True);p.add_argument('--reference',type=Path,required=True)
    p.add_argument('--cc',default='cc');p.add_argument('--rustc',default='rustc');p.add_argument('--go',required=True);p.add_argument('--skip-reexports',action='store_true');p.add_argument('--reference-supports-mixed-go',action='store_true',help='reference admits mixed Go; compare exact bytes rather than refusal');p.add_argument('--candidate-supports-static-go',action='store_true',help='positive-test four newly admitted static arithmetic fixtures');p.add_argument('--reference-supports-static-go',action='store_true',help='reference also admits static operations; compare exact bytes instead of refusal');p.add_argument('--report',type=Path)
    args=p.parse_args();result=qualify(args.dur,args.reference,args.cc,args.rustc,args.go,args.skip_reexports,args.reference_supports_mixed_go,args.candidate_supports_static_go,args.reference_supports_static_go);text=json.dumps(result,sort_keys=True,indent=2)+'\n'
    if args.report:
        with args.report.open('x') as file:file.write(text)
    print(text,end='')

if __name__=='__main__':main()
