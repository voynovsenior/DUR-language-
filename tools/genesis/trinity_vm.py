#!/usr/bin/env python3
"""Genesis reference VM differential checks against frozen independent source oracles."""
import argparse
import json
from pathlib import Path
import platform
import subprocess
import tempfile
import trinity as t
import trinity_ir2 as t2
import trinity_ir3 as t3


def observe(binary, wd, name, args, *, fuel=None, trace=None):
    cmd=[binary,'run','fixture.durir','--function',name]
    for a in args:
        cmd+=['--arg',str(a)]
    if fuel is not None: cmd+=['--fuel',str(fuel)]
    if trace is not None: cmd+=['--trace',str(trace)]
    actual=json.loads(t.run(cmd,wd))
    if actual.get("profile")!="genesis-vm-v1": raise ValueError("unexpected VM profile")
    return actual


def normalize(actual):
    if actual.get('outcome')=='returned':
        value=actual.get('value')
        if type(value) is not str or str(int(value))!=value or not t.MIN<=int(value)<=t.MAX:
            raise ValueError(f'not canonical decimal i64: {value!r}')
        return {'value':value}
    if actual.get('outcome')=='trapped':
        kind=actual.get('trap',{}).get('kind')
        if kind=='overflow': return {'trap':'i64_overflow'}
        if kind=='fuel_exhausted': return {'trap':'fuel_exhausted'}
    raise ValueError(f'unexpected VM outcome: {actual!r}')


def run_suite(binary,mod,label,mutate):
    source=mod.source(mutate)
    report={'profile':label,'source':source,'source_sha256':t.digest(source.encode()),
            'rows':[],'errors':[]}
    with tempfile.TemporaryDirectory(prefix='dur-trinity-vm-') as tmp:
        wd=Path(tmp)
        (wd/'fixture.dur').write_text(source,encoding='utf-8')
        try:
            t.run([binary,'ir','fixture.dur','--out','fixture.durir'],wd)
            report['ir_sha256']=t.digest((wd/'fixture.durir').read_bytes())
            for fn,args,expected in mod.fixtures():
                try:
                    full=observe(binary,wd,fn,args)
                    actual=normalize(full)
                    report['rows'].append({'function':fn,'args':list(map(str,args)),
                                           'expected':expected,'actual':actual,'vm':full})
                except (ValueError,OSError,subprocess.SubprocessError) as exc:
                    report['errors'].append({'function':fn,'args':list(map(str,args)),'error':str(exc)})
                    break
        except (ValueError,OSError,subprocess.SubprocessError) as exc:
            report['errors'].append({'error':str(exc)})
    return report


def trace_probes(binary):
    reports=[]
    with tempfile.TemporaryDirectory(prefix='dur-trinity-trace-') as tmp:
        wd=Path(tmp)
        (wd/'fixture.dur').write_text(t3.source(),encoding='utf-8')
        t.run([binary,'ir','fixture.dur','--out','fixture.durir'],wd)
        def probe(name,args,fuel,trace):
            return observe(binary,wd,name,args,fuel=fuel,trace=trace)
        def check(name, passed, facts):
            reports.append({'case':name,'passed':bool(passed),'facts':facts})
        safe=probe('armtrue',[1,t.MIN],6,64)
        events=safe['trace']
        check('lazy_unselected_overflow', normalize(safe)=={'value':'42'} and safe['fuel_used']==6
              and len(events)==12 and all(e['function']=='armtrue' for e in events),safe)
        check('repeat_trace_deterministic',safe==probe('armtrue',[1,t.MIN],6,64),safe)
        selected=probe('armtrue',[0,7],9,64)
        check('selected_call',normalize(selected)=={'value':'-7'} and selected['fuel_used']==9
              and any(e['function']=='neg' for e in selected['trace']),selected)
        trapped=probe('armtrue',[0,t.MIN],50,64)
        check('callee_trap_location',normalize(trapped)=={'trap':'i64_overflow'}
              and trapped['trap']['function']=='neg' and trapped['trap']['pc']==1
              and trapped['fuel_used']==8,trapped)
        short=probe('armtrue',[1,t.MIN],5,64)
        check('fuel_exact_boundary',normalize(short)=={'trap':'fuel_exhausted'}
              and short['fuel_used']==5 and short['trap']['function']=='armtrue',short)
        zero=probe('armtrue',[1,t.MIN],0,64)
        check('zero_fuel',normalize(zero)=={'trap':'fuel_exhausted'}
              and zero['fuel_used']==0 and zero['trap']['pc']==0,zero)
        capped=probe('armtrue',[1,t.MIN],6,2)
        check('trace_bound_and_prefix',normalize(capped)==normalize(safe)
              and capped['fuel_used']==6 and capped['trace_truncated'] is True
              and capped['trace']==events[:2],capped)
        off=probe('armtrue',[1,t.MIN],6,0)
        check('trace_off',normalize(off)==normalize(safe) and off['fuel_used']==6
              and off['trace']==[],off)
    return reports


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--dur',type=Path,required=True)
    p.add_argument('--report',type=Path,required=True);p.add_argument('--negative-control',action='store_true')
    a=p.parse_args(); binary=str(a.dur.resolve())
    suites=[run_suite(binary,m,label,a.negative_control) for label,m in [('IR1',t),('IR2',t2),('IR3',t3)]]
    rows=[r for s in suites for r in s['rows']]
    mismatches=sum(r['actual']!=r['expected'] for r in rows)
    errors=sum(len(s['errors']) for s in suites)
    expected=sum(len(m.fixtures()) for m in (t,t2,t3))
    try:
        probes=trace_probes(binary)
    except (ValueError,OSError,KeyError,subprocess.SubprocessError) as exc:
        probes=[{'case':'probe_execution','passed':False,'error':str(exc)}]
    probe_failures=sum(not q['passed'] for q in probes)
    status='mismatch' if mismatches or probe_failures else 'incomplete' if errors or len(rows)!=expected else 'passed'
    report={'schema':'dur.trinity.genesis-vm.v1','status':status,'proofs':[],
            'claim':'finite differential execution of Genesis VM, not frozen DUR2 DVM nor formal proof',
            'negative_control':a.negative_control,'machine':{'os':platform.system(),'arch':platform.machine()},
            'converter_sha256':t.digest(Path(binary).read_bytes()),'suites':suites,'trace_probes':probes,
            'counts':{'fixtures':expected,'observations':len(rows),'mismatches':mismatches,'errors':errors,'probe_checks':len(probes),'probe_failures':probe_failures}}
    a.report.write_text(json.dumps(report,separators=(',',':'))+'\n',encoding='utf-8')
    print(status,report['counts'])
    for s in suites:
        if s['errors']: print(s['profile'],s['errors'])
    return {'passed':0,'mismatch':1,'incomplete':2}[status]

if __name__=='__main__': raise SystemExit(main())
