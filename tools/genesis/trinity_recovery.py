#!/usr/bin/env python3
"""Finite differential verification of Morph Python and canonical recovery for IR1/2/3."""
import argparse
import json
from pathlib import Path
import platform
import re
import subprocess
import sys
import tempfile
import trinity as t
import trinity_ir2 as t2
import trinity_ir3 as t3


def structural_ir(raw):
    """Discard only source byte ranges; keep names, parameters, headers and op order."""
    lines=raw.decode('ascii').splitlines()
    result=[]
    for line in lines:
        if line.startswith('fn '):
            words=line.split(' ')
            if len(words)<4 or not all(n.isdigit() for n in words[2:4]):
                raise ValueError('bad fn header')
            line=' '.join(words[:2]+words[4:])
        result.append(line)
    return '\n'.join(result)+'\n'


def python_runner(cases):
    # Python exports are trusted compiler output from fixed source fixtures only.
    # Every invocation's result is serialized as one exact decimal or overflow.
    lines=['import generated as target']
    for name,args,_ in cases:
        joined=', '.join(map(str,args))
        lines.extend(['try:', f'    value = target.dur_fn_{name}({joined})',
                      'except target.DurOverflow:', '    print("overflow")', 'else:',
                      '    if type(value) is int: print(value)',
                      '    else: raise ValueError("bad Python result")'])
    return '\n'.join(lines)+'\n'


def reject(cmd,wd,out):
    p=subprocess.run(cmd,cwd=wd,capture_output=True,timeout=30)
    diagnostic=p.stderr.decode(errors='replace')[-1000:]
    return {'rejected':p.returncode>0 and not out.exists(), 'exit':p.returncode,
            'diagnostic':diagnostic}


def side_checks(binary,wd):
    original=(wd/'original.durir').read_bytes()
    results={}
    for name,cmd in [('recover',['recover','original.durir']),
                     ('importc',['import','from.c','--from','c','--ir','original.durir']),
                     ('importr',['import','from.rs','--from','rust','--ir','original.durir'])]:
        f=name+'.dur'; t.run([binary,*cmd,'--out',f],wd)
        wire=t.run([binary,'ir',f],wd)
        results[name]={'structural_equal':structural_ir(original)==structural_ir(wire),
                       'recovered_source_sha256':t.digest((wd/f).read_bytes()),
                       'reencoded_sha256':t.digest(wire)}
    for target,ext in [('c','c'),('rust','rs'),('python','py')]:
        direct=t.run([binary,'convert','fixture.dur','--to',target],wd)
        from_ir=t.run([binary,'convert','original.durir','--to',target],wd)
        results['convert_source_ir_'+target]={'equal':direct==from_ir}
        (wd/('from.'+ext)).write_bytes(direct)
    # Explicitly altered target and mismatched valid IR: no silent acceptance.
    for target,ext in [('c','c'),('rust','rs')]:
        source=(wd/('from.'+ext)).read_bytes()
        bad=wd/('changed.'+ext)
        bad.write_bytes(source.replace(b'dur_fn_', b'changed_fn_', 1))
        out=wd/('changed-'+ext+'.dur')
        results['changed_'+target]=reject([binary,'import',str(bad),'--from',target,'--ir','original.durir','--out',str(out)],wd,out)
        out=wd/('wrong-'+ext+'.dur')
        results['wrong_ir_'+target]=reject([binary,'import','from.'+ext,'--from',target,'--ir','wrong.durir','--out',str(out)],wd,out)
    out=wd/'invalid.dur'
    results['invalid_ir']=reject([binary,'recover','invalid.durir','--out',str(out)],wd,out)
    return results


def run_suite(binary, cc, rustc, python, module, label, mutate=False):
    cases=module.fixtures(); source=module.source(mutate)
    rows=[{'function':f,'args':list(map(str,args)),'expected':e,'actual':{}} for f,args,e in cases]
    report={'profile':label,'rows':rows,'errors':{},'targets':{},'checks':{},'source':source,
            'source_sha256':t.digest(source.encode()),'negative_control':mutate}
    with tempfile.TemporaryDirectory(prefix='dur-recovery-') as tmp:
        wd=Path(tmp);(wd/'fixture.dur').write_text(source,encoding='utf-8')
        try:
            t.run([binary,'ir','fixture.dur','--out','original.durir'],wd)
            (wd/'wrong.dur').write_text('int main(){return 12345;}',encoding='ascii')
            t.run([binary,'ir','wrong.dur','--out','wrong.durir'],wd)
            (wd/'invalid.durir').write_bytes(b'DURIR 999 i64-checked\n')
            for ext,target in [('c','c'),('rs','rust')]:
                t.run([binary,'convert','fixture.dur','--to',target,'--out','from.'+ext],wd)
            report['checks']=side_checks(binary,wd)
        except (ValueError,OSError,subprocess.SubprocessError) as exc:
            report['errors']['recovery']=str(exc)
        targets=[('c','fixture.dur','c',cc),('rust','fixture.dur','rs',rustc),
                 ('python','fixture.dur','py',python),('recover_python','recover.dur','py',python),
                 ('importc_python','importc.dur','py',python),('importr_python','importr.dur','py',python)]
        for name,src,ext,tool in targets:
            kind={'c':'c','rs':'rust','py':'python'}[ext]
            info=report['targets'][name]={'status':'incomplete','tested':0,'mismatches':0}
            try:
                filename='generated.'+ext
                # Fresh bytes each run; no stale module cache when recovered output changes.
                (wd/filename).write_bytes(t.run([binary,'convert',src,'--to',kind],wd))
                info['generated_sha256']=t.digest((wd/filename).read_bytes())
                info['compiler']=t.run([tool,'--version'],wd).decode().splitlines()[0]
                runner='runner.'+ext
                (wd/runner).write_text(python_runner(cases) if ext=='py' else t.runner(cases,kind),encoding='utf-8')
                if ext=='py':
                    stdout=t.run([tool,'-B',runner],wd)
                else:
                    flags=['-std=c11','-O2'] if ext=='c' else ['--edition=2021','-O']
                    t.run([tool,*flags,runner,'-o','./test-'+name],wd)
                    stdout=t.run(['./test-'+name],wd)
                actual=t.parse_output(stdout,len(cases))
                for r,v in zip(rows,actual):
                    r['actual'][name]=v
                    info['mismatches']+=v!=r['expected']
                info['tested']=len(actual)
                info['status']='mismatch' if info['mismatches'] else 'passed'
            except (ValueError,OSError,subprocess.SubprocessError) as exc:
                report['errors'][name]=str(exc)
    return report


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--dur',type=Path,required=True);p.add_argument('--report',type=Path,required=True)
    p.add_argument('--cc',default='cc');p.add_argument('--rustc',default='rustc');p.add_argument('--python',default=sys.executable)
    p.add_argument('--negative-control',action='store_true')
    a=p.parse_args(); binary=str(a.dur.resolve())
    suites=[run_suite(binary,a.cc,a.rustc,a.python,m,label,a.negative_control) for label,m in [('IR1',t),('IR2',t2),('IR3',t3)]]
    checks=[v for s in suites for v in s['checks'].values()]
    failures=sum(not r.get('structural_equal',r.get('equal',r.get('rejected',False))) for r in checks)
    observations=sum(v['tested'] for s in suites for v in s['targets'].values())
    mismatches=sum(v['mismatches'] for s in suites for v in s['targets'].values())
    errors=sum(len(s['errors']) for s in suites)
    status='mismatch' if mismatches or failures else 'incomplete' if errors else 'passed'
    report={'schema':'dur.trinity.recovery.v1','status':status,'proofs':[],
            'claim':'finite executable observations, canonical recovery only; no arbitrary source importer',
            'machine':{'os':platform.system(),'arch':platform.machine()},'converter_sha256':t.digest(Path(binary).read_bytes()),
            'counts':{'fixtures':sum(len(s['rows']) for s in suites),'observations':observations,
                      'mismatches':mismatches,'checks':len(checks),'failed_checks':failures,'errors':errors},'suites':suites}
    a.report.write_text(json.dumps(report,separators=(',',':'))+'\n',encoding='utf-8')
    print(status,report['counts']);
    for s in suites:
        if s['errors']: print(s['profile'],s['errors'])
    return {'passed':0,'mismatch':1,'incomplete':2}[status]

if __name__=='__main__': raise SystemExit(main())
