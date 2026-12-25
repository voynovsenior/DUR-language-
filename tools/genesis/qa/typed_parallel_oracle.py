"""Actual threaded typed jobs compared to serial VM and independent scalar results."""
import itertools,json,subprocess,sys,tempfile
from pathlib import Path
MIN,MAX=-(1<<63),(1<<63)-1
SOURCE='''int add(int a,int b){return a+b;}
int divide(int a,int b){return a/b;}
int shift(int a,int b){return a<<b;}
bool less(int a,int b){return a<b;}
int choose(bool f,int a,int b){if(f){return add(a,b);}else{return divide(a,b);}}
int main(){return 0;}'''

def expected(name,args):
    if name=='less':return 'returned',{'bool':args[0]<args[1]}
    if name=='main':return 'returned',{'int':'0'}
    if name=='choose':return expected('add' if args[0] else 'divide',args[1:])
    a,b=args
    if name=='divide':
        if b==0:return 'trapped','division_by_zero'
        v=abs(a)//abs(b);v=-v if (a<0)!=(b<0) else v
    elif name=='shift':
        if b<0 or b>=64:return 'trapped','invalid_shift'
        # IR8 checked left shifts reject mathematical i64 overflow.
        v=a<<b
    else:v=a+b
    if not MIN<=v<=MAX:return 'trapped','overflow'
    return 'returned',{'int':str(v)}

def main(binary,reference):
    binary,reference=Path(binary).resolve(),Path(reference).resolve()
    def call(c,*flags,ok=True):
        p=subprocess.run([c,'typed',*flags],capture_output=True,timeout=20)
        assert (p.returncode==0)==ok,(flags,p.stdout,p.stderr)
        return p.stdout
    jobs=[('add',(a,b)) for a,b in itertools.product((MIN,-1,0,42,MAX),(-1,1))]
    jobs += [('divide',(a,b)) for a,b in itertools.product((MIN,-1,0,42,MAX),(-1,0,2))]
    jobs += [('shift',(a,b)) for a,b in itertools.product((-1,0,42,MAX),(-1,0,63,64))]
    jobs += [('less',(a,b)) for a,b in [(-1,0),(MIN,MAX),(MAX,MIN),(0,0)]]
    jobs += [('choose',(f,a,b)) for f,a,b in itertools.product((False,True),(MIN,42),(-1,0,2))]
    jobs += [('main',())]
    assert len(jobs)<=64
    with tempfile.TemporaryDirectory() as td:
        root=Path(td);src=root/'sample.dur';ir=root/'sample.durir';manifest=root/'jobs.txt'
        src.write_text(SOURCE)
        wire=call(binary,'ir',str(src));assert wire==call(reference,'ir',str(src));ir.write_bytes(wire)
        manifest.write_text('DURJOBS 1\n'+''.join('job '+name+''.join(' '+str(x).lower() for x in args)+'\n' for name,args in jobs));data=manifest.read_bytes()
        comparisons=semantic=repeat=0
        for path in (src,ir):
            for fuel in (0,64):
                serial=[]
                for name,args in jobs:
                    flags=['run',str(path),'--function',name,'--fuel',str(fuel),'--slot-budget','128']
                    for x in args:flags+=['--arg',str(x).lower()]
                    report=json.loads(call(binary,*flags));serial.append(report)
                    if fuel==64:
                        kind,v=expected(name,args)
                        assert report['outcome']==kind,(name,args,report,kind,v)
                        assert (report['value'] if kind=='returned' else report['trap']['kind'])==v,(name,args,report,v)
                        semantic+=1
                for workers in (1,2,3,8):
                    flags=['parallel',str(path),'--jobs',str(manifest),'--workers',str(workers),'--fuel',str(fuel),'--slot-budget','128']
                    raw=call(binary,*flags);assert call(binary,*flags)==raw;repeat+=1
                    result=json.loads(raw);assert result['workers_started']==workers
                    assert result['total_fuel_limit']==fuel*len(jobs) and result['concurrent_slot_limit']==128*workers
                    for i,(row,ref) in enumerate(zip(result['rows'],serial)):
                        assert row['index']==i and row['worker']==i%workers and row['function']==jobs[i][0]
                        assert row['static_live_scalar_slots']==ref['static_live_scalar_slots'] and row['peak_live_scalar_slots']==ref['peak_live_scalar_slots']
                        expected_report={k:v for k,v in ref.items() if k not in ('slot_budget','static_live_scalar_slots','peak_live_scalar_slots')}
                        assert row['result']==expected_report,(row,ref);comparisons+=1
                    assert len(result['rows'])==len(jobs) and manifest.read_bytes()==data
        negatives=[
            b'DURJOBS 1\n',b'DURJOBS 2\njob main\n',b'DURJOBS 1\njob main',
            b'DURJOBS 1\njob  main\n',b'DURJOBS 1\njob main\n\n',
            b'DURJOBS 1\njob add 01 2\n',b'DURJOBS 1\njob add true 2\n',
            b'DURJOBS 1\njob main\njob absent\n',b'DURJOBS 1\njob add 1\n',
            b'DURJOBS 1\n'+b'job main\n'*65]
        output=root/'no-output.json'
        refused=0
        for bad in negatives:
            manifest.write_bytes(bad);call(binary,'parallel',str(src),'--jobs',str(manifest),'--workers','2','--out',str(output),ok=False)
            assert not output.exists() and manifest.read_bytes()==bad;refused+=1
        manifest.write_bytes(data)
        for flags in [('--workers','0'),('--workers','9'),('--workers','2','--fuel','65537'),('--workers','2','--slot-budget','4097'),('--workers','2','--slot-budget','0'),('--workers','2','--trace','1'),('--workers','2','--workers','3')]:
            call(binary,'parallel',str(src),'--jobs',str(manifest),*flags,'--out',str(output),ok=False)
            assert not output.exists();refused+=1
        # Exact configured upper limits, with genuine eight-worker dispatch.
        manifest.write_text('DURJOBS 1\n'+'job main\n'*64)
        maxbatch=json.loads(call(binary,'parallel',str(src),'--jobs',str(manifest),'--workers','8','--fuel','65536','--slot-budget','4096'))
        assert maxbatch['workers_started']==8 and maxbatch['total_fuel_limit']==4194304 and maxbatch['concurrent_slot_limit']==32768
        assert len(maxbatch['rows'])==64
        for i,row in enumerate(maxbatch['rows']):
            assert row['index']==i and row['worker']==i%8 and row['result']['value']=={'int':'0'}
        # A requested count larger than job count starts only one actual worker.
        manifest.write_text('DURJOBS 1\njob main\n')
        single=json.loads(call(binary,'parallel',str(src),'--jobs',str(manifest),'--workers','8'));assert single['workers_started']==1
        output.write_bytes(b'preserve');call(binary,'parallel',str(src),'--jobs',str(manifest),'--workers','1','--out',str(output),ok=False);assert output.read_bytes()==b'preserve'
        print(f'{comparisons} ordered threaded/serial exact rows; {semantic} independent semantic cases; {repeat} repeated exact JSON batches; {refused} malformed/cap refusals; 1 exact prior IR; 2 worker/output checks; 1 exact maximum-budget batch with 64 ordered rows')
if __name__=='__main__':main(*sys.argv[1:])
