#!/usr/bin/env python3
"""Independent graph scheduling oracle plus exact serial checked VM results."""
import itertools
import json
from pathlib import Path
import subprocess
import sys
import tempfile


def run(exe, *args, ok=True):
    p = subprocess.run([exe, 'typed', *map(str, args)], capture_output=True, timeout=30)
    if ok:
        assert p.returncode == 0, (args, p.stderr)
        return p.stdout
    assert p.returncode != 0 and not p.stdout, (args, p.stdout, p.stderr)


def main(new, old):
    nrows = batches = independent = negative = repeat = legacy = max_rows = 0
    src_code = ('int add(int a,int b){return a+b;} int div(int a,int b){return a/b;}'
                'bool pos(int x){return x>0;} int choose(bool b,int x,int y){if(b){return x;}else{return y;}}'
                'int main(){return 0;}')
    with tempfile.TemporaryDirectory() as td:
        root = Path(td); src = root/'flow.dur'; wire = root/'flow.durir'; jobs = root/'jobs.txt'
        src.write_text(src_code); wire.write_bytes(run(new,'ir',src)); assert wire.read_bytes()==run(old,'ir',src);legacy+=1
        def batch(rows, workers, fuel=128, slots=64, source=src):
            jobs.write_text('DURFLOW 1\n'+'\n'.join('job '+fn+''.join(' '+str(a).lower() for a in args) for fn,args in rows)+'\n')
            return run(new,'flow',source,'--jobs',jobs,'--workers',workers,'--fuel',fuel,'--slot-budget',slots)
        for a,b,d in itertools.product([-2,0,2,2**63-1],[-1,1],[0,2]):
            rows=[('add',(a,b)),('div',(9,d)),('pos',('@0',)),('add',('@1','@0')),('choose',('@2',42,0)),('add',('@4','@3')),('add',(20,22))]
            for workers in (1,2,8):
                for fuel in (0,128):
                    for source in (src,wire):
                        raw=batch(rows,workers,fuel,source=source); report=json.loads(raw); batches+=1
                        done=[]; waves=[]; used={}
                        for i,(fn,args) in enumerate(rows):
                            deps=[int(x[1:]) for x in args if isinstance(x,str) and x.startswith('@')]
                            wave=max([waves[x]+1 for x in deps],default=0); waves.append(wave)
                            failed=[x for x in deps if done[x].get('outcome')!='returned']
                            row=report['rows'][i]; assert (row['index'],row['wave'],row['function'])==(i,wave,fn),row
                            if failed:
                                assert row=={'index':i,'wave':wave,'function':fn,'status':'cancelled','predecessor':min(failed)},row
                                done.append({})
                            else:
                                val=[]
                                for x in args:
                                    if isinstance(x,str) and x.startswith('@'):
                                        v=done[int(x[1:])]['value']; val.append(v.get('int',v.get('bool')))
                                    else: val.append(x)
                                argv=[y for v in val for y in ('--arg',str(v).lower())]
                                serial=json.loads(run(new,'run',source,'--function',fn,*argv,'--fuel',fuel,'--slot-budget',64))
                                assert row['status']=='executed'
                                assert row['static_live_scalar_slots']==serial.pop('static_live_scalar_slots')
                                assert row['peak_live_scalar_slots']==serial.pop('peak_live_scalar_slots')
                                assert serial.pop('slot_budget')==64
                                assert row['result']==serial,(row,serial)
                                used.setdefault(wave,[]).append(row['worker']); done.append(serial)
                            nrows+=1
                        counts=[]
                        for wave in range(max(waves)+1):
                            workers_actual=min(workers,len(used.get(wave,[]))); counts.append(workers_actual)
                            assert used.get(wave,[])==[i%workers_actual for i in range(len(used.get(wave,[])))],used
                        assert report['workers_per_wave']==counts
                        assert report['total_fuel_limit']==fuel*len(rows)
                        assert report['concurrent_slot_limit']==64*max(counts)
                        if fuel==128:
                            # Independent arithmetic and dependency semantics, not VM self-comparison.
                            expected0=a+b
                            valid0=-(2**63)<=expected0<2**63
                            assert (done[0]['outcome']=='returned')==valid0
                            if valid0: assert int(done[0]['value']['int'])==expected0
                            else: assert done[0]['trap']['kind']=='overflow'
                            assert (done[1]['outcome']=='returned')==(d!=0)
                            if d: assert int(done[1]['value']['int'])==9//d
                            else: assert done[1]['trap']['kind']=='division_by_zero'
                            assert int(done[6]['value']['int'])==42
                            assert done[4].get('outcome')==('returned' if valid0 else None)
                            if valid0: assert int(done[4]['value']['int'])==(42 if expected0>0 else 0)
                            independent+=1
                        if a==0 and b==1 and d==2 and source==src:
                            assert raw==batch(rows,workers,fuel,source=source);repeat+=1
        for text in ['DURFLOW 2\njob main\n','DURFLOW 1\n','DURFLOW 1\njob main','DURFLOW 1\njob  main\n',
                     'DURFLOW 1\njob add @0 0\n','DURFLOW 1\njob add @1 0\njob main\n','DURFLOW 1\njob main\njob add @00 0\n',
                     'DURFLOW 1\njob pos 0\njob add @0 0\n','DURFLOW 1\njob div 9 0\njob missing @0\n',
                     'DURFLOW 1\njob div 9 0\njob add @0 true\n','DURFLOW 1\njob add 1\n','DURFLOW 1\njob add +1 0\n',
                     'DURFLOW 1\njob add @-1 0\n','DURFLOW 1\njob add @9999999999999999999999999 0\n',
                     'DURFLOW 1\n'+'job main\n'*65]:
            jobs.write_text(text);run(new,'flow',src,'--jobs',jobs,'--workers',2,ok=False);negative+=1
        jobs.write_text('DURFLOW 1\njob main\n');
        for args in [('--workers',0),('--workers',9),('--workers',1,'--fuel',65537),('--workers',1,'--slot-budget',4097),('--workers',1,'--slot-budget',0),('--workers',1,'--workers',2)]:
            run(new,'flow',src,'--jobs',jobs,*args,ok=False);negative+=1
        chain=[('main',())]+[('add',(f'@{i-1}',1)) for i in range(1,64)]
        r=json.loads(batch(chain,8)); assert len(r['rows'])==64 and r['workers_per_wave']==[1]*64
        for i,row in enumerate(r['rows']): assert row['wave']==i and int(row['result']['value']['int'])==i;max_rows+=1
        # All jobs after trap remain cancelled, actual accounting zero workers in all dependent waves.
        chain[0]=('div',(9,0));r=json.loads(batch(chain,8)); assert r['workers_per_wave']==[1]+[0]*63
        for i,row in enumerate(r['rows'][1:],1): assert row['predecessor']==i-1 and row['status']=='cancelled';max_rows+=1
        # No regression of previous independent parallel command output, strict bytes.
        jobs.write_text('DURJOBS 1\njob add 20 22\njob div 9 0\n'); argv=('parallel',src,'--jobs',jobs,'--workers',2)
        assert run(new,*argv)==run(old,*argv);legacy+=1
    print(dict(rows=nrows,batches=batches,independent_graphs=independent,exact_repeats=repeat,refusals=negative,legacy_exact=legacy,max_chain_rows=max_rows))

if __name__=='__main__': main(*sys.argv[1:])
