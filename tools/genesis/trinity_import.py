#!/usr/bin/env python3
"""Actual independent source-only Morph importer differential corpus."""
import argparse
import itertools
import json
from pathlib import Path
import platform
import subprocess
import tempfile
import sys
import trinity as t
import trinity_vm as tv
import trinity_ir3 as t3
import trinity_recovery as tr
from trinity_ir2 import Function

# Explicit independently authored AST descriptions. Native C overflowing
# inputs are undefined; DUR import intentionally extends these as checked traps.
FUNCS={
    'square':Function('x',(),('*','x','x')),
    'sum':Function('xy',(),('+','x','y')),
    'difference':Function('xy',(),('-','x','y')),
    'negate':Function('x',(),('-','x')),
    'multiply':Function('xy',(),('*','x','y')),
    'repeated':Function('x',(),('-',('+','x',1),1)),
    'zeroafter':Function('xy',(),('*',('+','x','y'),0)),
    'fixed':Function('',(), 49),
    'mixed':Function('xy',(),('-',('*','x',3),('-','y'))),
    'callsquare':Function('x',(('a',('call','square','x')),),('+','a',1)),
    'repeatbind':Function('x',(('a',('+','x',1)),('b',('-','a',1))),('-', 'a','b')),
    'lazy':Function('xy',(),('if',('==','x',0),('call','negate','y'),42)),
    'signedcmp':Function('xy',(),('if',('<','x','y'),137,-29)),
    'eagercond':Function('xy',(),('if',('>',('+','x',1),'y'),1,0)),
    'aftercall':Function('xy',(('a',('call','square','x')),),('if',('<','a','y'),'a','y')),
}


def evaluate(tree, env):
    if not isinstance(tree,tuple):
        return tree if isinstance(tree,int) else env[tree]
    op,*args=tree
    if op=='call':
        fn,*xs=args
        return invoke(fn,[evaluate(v,env) for v in xs])
    if op=='if':
        cond,yes,no=args
        return evaluate(yes if evaluate(cond,env) else no,env)
    if op in t3.CMP:
        a,b=[evaluate(v,env) for v in args]
        return t3.CMP[op](a,b)
    return t.evaluate((op,*[evaluate(v,env) for v in args]),{})


def invoke(name,args):
    f=FUNCS[name]
    env=dict(zip(f.params,args))
    for local,value in f.bindings: env[local]=evaluate(value,env)
    return evaluate(f.returns,env)


def c_expr(tree):
    if not isinstance(tree,tuple): return str(tree)
    op,*args=tree
    if op=='call':
        return args[0]+'('+', '.join(c_expr(a) for a in args[1:])+')'
    if len(args)==1: return '(-'+c_expr(args[0])+')'
    return '('+c_expr(args[0])+' '+op+' '+c_expr(args[1])+')'


def rust_expr(tree):
    if not isinstance(tree,tuple):
        return str(tree)+'i64' if isinstance(tree,int) else tree
    op,*args=tree
    if op=='call':
        return args[0]+'('+', '.join(rust_expr(a) for a in args[1:])+')'
    if op in t3.CMP: return rust_expr(args[0])+' '+op+' '+rust_expr(args[1])
    if len(args)==1:
        return '('+rust_expr(args[0])+').checked_neg().unwrap()'
    return '('+rust_expr(args[0])+').checked_'+{'+':'add','-':'sub','*':'mul'}[op]+'('+rust_expr(args[1])+').unwrap()'


def source(lang,mutate=False):
    lines=['#include <stdint.h>','int64_t main(void) { return 0; }'] if lang=='c' else ['fn main() -> i64 { 0i64 }']
    for name,f in FUNCS.items():
        ret=f.returns
        if mutate and name=='difference':
            ret=('-', 'y','x')
        if lang=='c':
            args=', '.join('int64_t '+x for x in f.params) or 'void'
            body=' '.join('int64_t '+n+' = '+c_expr(v)+';' for n,v in f.bindings)
            if isinstance(ret,tuple) and ret[0]=='if':
                _,cond,yes,no=ret
                stmt='if '+c_expr(cond)+' { return '+c_expr(yes)+'; } else { return '+c_expr(no)+'; }'
            else: stmt='return '+c_expr(ret)+';'
            lines.append('int64_t '+name+'('+args+') { '+body+' '+stmt+' }')
        else:
            args=', '.join(x+': i64' for x in f.params)
            body=' '.join('let '+n+': i64 = '+rust_expr(v)+';' for n,v in f.bindings)
            if isinstance(ret,tuple) and ret[0]=='if':
                _,cond,yes,no=ret
                stmt='if '+rust_expr(cond)+' { '+rust_expr(yes)+' } else { '+rust_expr(no)+' }'
            else: stmt=rust_expr(ret)
            lines.append('fn '+name+'('+args+') -> i64 { '+body+' '+stmt+' }')
    return '\n'.join(lines)+'\n'


def fixtures():
    out=[]
    for name,f in FUNCS.items():
        for args in itertools.product(t.EDGES,repeat=len(f.params)):
            try: exp={'value':str(invoke(name,args))}
            except OverflowError: exp={'trap':'i64_overflow'}
            out.append((name,args,exp))
    return out


def check_rejections(binary,wd,lang):
    bad={
        'c':{'int_width':'int32_t f(int32_t x){return x;}',
             'division':'int64_t f(int64_t x){return x/2;}',
             'pointer':'int64_t f(int64_t *x){return *x;}',
             'external':'int64_t f(int64_t x){return system(x);}'},
        'rust':{'unchecked':'fn f(x:i64)->i64 { x + 1 }',
                'wrong_type':'fn f(x:i32)->i32 { x }',
                'bad_wrap':'fn f(x:i64)->i64 { x.wrapping_add(1) }',
                'unsafe':'unsafe fn f(x:i64)->i64 { x }'},
    }
    rows=[]
    for name,src in bad[lang].items():
        src=('#include <stdint.h>\nint64_t main(void){return 0;}\n' if lang=='c'
             else 'fn main()->i64 { 0i64 }\n')+src
        ext='c' if lang=='c' else 'rs'
        pth=wd/('bad.'+ext); pth.write_text(src,encoding='ascii')
        out=wd/(name+'.dur')
        p=subprocess.run([binary,'import-source',str(pth),'--from',lang,'--out',str(out)],
                         cwd=wd,capture_output=True,timeout=30)
        rows.append({'case':name,'source':src,'exit':p.returncode,
                     'rejected':p.returncode>0 and not out.exists(),'diagnostic':p.stderr.decode(errors='replace')[-1000:]})
    return rows


def run_language(binary,lang,mutate,cc,rustc,python):
    src=source(lang,mutate); report={'language':lang,'source':src,'source_sha256':t.digest(src.encode()),
                                     'rows':[],'errors':[],'rejections':[],'exports':{}}
    with tempfile.TemporaryDirectory(prefix='dur-trinity-import-') as tmp:
        wd=Path(tmp); ext='c' if lang=='c' else 'rs'
        filename='fixture.'+ext
        (wd/filename).write_text(src,encoding='ascii')
        try:
            t.run([binary,'import-source',filename,'--from',lang,'--out','fixture.dur'],wd)
            report['dur_source']=(wd/'fixture.dur').read_text(encoding='utf-8')
            t.run([binary,'ir','fixture.dur','--out','fixture.durir'],wd)
            report['ir_sha256']=t.digest((wd/'fixture.durir').read_bytes())
            for fn,args,expected in fixtures():
                actual=tv.normalize(tv.observe(binary,wd,fn,args))
                report['rows'].append({'function':fn,'args':list(map(str,args)),'expected':expected,'actual':actual})
            report['rejections']=check_rejections(binary,wd,lang)
            for target, ext, tool in [('c','c',cc),('rust','rs',rustc),('python','py',python)]:
                info=report['exports'][target]={'tested':0,'mismatches':0}
                emitted='generated.'+ext
                t.run([binary,'convert','fixture.durir','--to',target,'--out',emitted],wd)
                info['generated_sha256']=t.digest((wd/emitted).read_bytes())
                runner='runner.'+ext
                (wd/runner).write_text(tr.python_runner(fixtures()) if target=='python' else t.runner(fixtures(),target),encoding='utf-8')
                if target=='python':
                    stdout=t.run([tool,'-B',runner],wd)
                else:
                    flags=['-std=c11','-O2'] if target=='c' else ['--edition=2021','-O']
                    t.run([tool,*flags,runner,'-o','./test-'+target],wd)
                    stdout=t.run(['./test-'+target],wd)
                actual=t.parse_output(stdout,len(fixtures()))
                for row,value in zip(report['rows'],actual):
                    row.setdefault('exports',{})[target]=value
                    info['mismatches']+=value!=row['expected']
                info['tested']=len(actual)
        except (ValueError,OSError,subprocess.SubprocessError) as exc:
            report['errors'].append(str(exc))
    return report


def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('--dur',type=Path,required=True)
    p.add_argument('--report',type=Path,required=True); p.add_argument('--negative-control',action='store_true')
    p.add_argument('--cc',default='cc');p.add_argument('--rustc',default='rustc');p.add_argument('--python',default=sys.executable)
    a=p.parse_args(); binary=str(a.dur.resolve())
    suites=[run_language(binary,l,a.negative_control,a.cc,a.rustc,a.python) for l in ('c','rust')]
    rows=[r for s in suites for r in s['rows']]; rejects=[r for s in suites for r in s['rejections']]
    expected=2*len(fixtures())
    counts={'observations':len(rows),'expected':expected,'mismatches':sum(r['actual']!=r['expected'] for r in rows),
            'reject_checks':len(rejects),'unexpected_accepts':sum(not r['rejected'] for r in rejects),
            'errors':sum(len(s['errors']) for s in suites)}
    counts['export_observations']=sum(v['tested'] for s in suites for v in s['exports'].values())
    counts['export_mismatches']=sum(v['mismatches'] for s in suites for v in s['exports'].values())
    status='mismatch' if counts['export_mismatches'] or counts['mismatches'] or counts['unexpected_accepts'] else 'incomplete' if counts['errors'] or len(rows)!=expected or counts['export_observations']!=expected*3 else 'passed'
    report={'schema':'dur.trinity.source-import.v1','status':status,'proofs':[],
            'claim':'finite behavior observations of manually-authored admitted C/Rust source; no native C overflow equivalence',
            'negative_control':a.negative_control,'machine':{'os':platform.system(),'arch':platform.machine()},
            'converter_sha256':t.digest(Path(binary).read_bytes()),'counts':counts,'suites':suites}
    a.report.write_text(json.dumps(report,separators=(',',':'))+'\n',encoding='utf-8')
    print(status,counts)
    for s in suites:
        if s['errors']: print(s['language'],s['errors'])
    return {'passed':0,'mismatch':1,'incomplete':2}[status]

if __name__=='__main__': raise SystemExit(main())
