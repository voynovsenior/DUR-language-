#!/usr/bin/env python3
import itertools,json,subprocess,sys,tempfile
from pathlib import Path

def run(exe,*args,ok=True):
    p=subprocess.run([exe,'typed',*map(str,args)],capture_output=True,timeout=30)
    if ok: assert p.returncode==0,(args,p.stderr);return p.stdout
    assert p.returncode!=0 and not p.stdout,(args,p.stdout,p.stderr)

def main(new,old):
    wire=reports=independent=reject=compat=repeat=0
    with tempfile.TemporaryDirectory() as d:
        d=Path(d);src=d/'p.dur';ir=d/'p.durir';flow=d/'a.durflow';jobs=d/'jobs'
        src.write_text('int add(int a,int b){return a+b;}bool pos(int x){return x>0;}int select(bool b,int x,int y){if(b){return x;}else{return y;}}int div(int a,int b){return a/b;}int main(){return 0;}')
        ir.write_bytes(run(new,'ir',src));assert ir.read_bytes()==run(old,'ir',src);compat+=1
        for x,y,z in itertools.product([-2,0,42,2**63-1],[-1,1],[0,2]):
            flow.write_text(f'// named futures\nasync flow {{ int a=spawn add({x},{y}); bool b=spawn pos(await a);\n int c=spawn select(await b,await a,0); int d=spawn div(9,{z}); int e=spawn add(await d,await c); await e; }}\n')
            expected=f'DURFLOW 1\njob add {x} {y}\njob pos @0\njob select @1 @0 0\njob div 9 {z}\njob add @3 @2\n'.encode()
            for source in (src,ir):
                got=run(new,'lower-flow',source,'--flow',flow);assert got==expected;wire+=1;jobs.write_bytes(expected)
                for workers,fuel in itertools.product((1,2,8),(0,128)):
                    args=('--workers',workers,'--fuel',fuel,'--slot-budget',64)
                    raw=run(new,'async-flow',source,'--flow',flow,*args);r=json.loads(raw)
                    assert r['future_names']==list('abcde') and r['terminal_awaits']==[4]
                    exact=run(old,'flow',source,'--jobs',jobs,*args)
                    assert r['flow']==json.loads(exact),r
                    assert exact==run(new,'flow',source,'--jobs',jobs,*args);compat+=1
                    rows=r['flow']['rows'];reports+=1
                    if fuel==128:
                        valid=-(2**63)<=x+y<2**63 and z!=0
                        if valid:
                            v=9//z+max(x+y,0)
                            if v<2**63: assert int(rows[4]['result']['value']['int'])==v
                            else: assert rows[4]['result']['trap']['kind']=='overflow'
                        else: assert rows[4]['status']=='cancelled'
                        independent+=1
                    if x==0 and y==1 and z==2 and source==src:
                        assert raw==run(new,'async-flow',source,'--flow',flow,*args);repeat+=1
        for text in ['async flow {}','async flow { int a=spawn add(1,2); }','async flow { int a=spawn add(1,2);int b=spawn add(1,2);await a; }','async flow { int a=spawn add(1,2); await b; }','async flow { int a=spawn add(1,2);await a;await a; }','async flow { int a=spawn add(1,2); await a; int b=spawn add(1,2);await b; }','async flow { bool a=spawn add(1,2);await a; }','async flow { int a=spawn add(await a,2);await a; }','async flow {int a=spawn add(1,2);int b=spawn add(a,2);await b; }','async flow {bool a=spawn pos(1);int b=spawn add(await a,2);await b; }','async flow {int a=spawn add(1,2);int a=spawn add(3,4);await a; }','async flow {int a=spawn add(+1,2);await a; }','async flow {int a=spawn add(-0,2);await a; }','async flow {int a=spawn add(01,2);await a; }','async flow {int a=spawn add(1,2,);await a; }','async flow {int a=spawn add(1);await a; }','async flow {int a=spawn missing();await a; }','async flow {int a=spawn add(1,2);await a;} garbage','async flow {int await=spawn add(1,2);await await;}','async flow {int а=spawn add(1,2);await а;}','async flow {int a=spawn add(1,2);await a;}'+(' '*16384)]:
            flow.write_text(text);run(new,'lower-flow',src,'--flow',flow,ok=False);run(new,'async-flow',src,'--flow',flow,'--workers',2,ok=False);reject+=2
        flow.write_text('async flow { int a=spawn add(20,22); await a; }')
        for args in [('--workers',0),('--workers',9),('--workers',2,'--fuel',65537),('--workers',2,'--slot-budget',4097)]:run(new,'async-flow',src,'--flow',flow,*args,ok=False);reject+=1
        names=[f'a{i}' for i in range(64)]
        text='async flow { int a0=spawn add(0,0);'+''.join(f'int a{i}=spawn add(await a{i-1},1);' for i in range(1,64))+'await a63; }';flow.write_text(text)
        r=json.loads(run(new,'async-flow',src,'--flow',flow,'--workers',8));assert r['future_names']==names and r['terminal_awaits']==[63]
        for i,row in enumerate(r['flow']['rows']):assert int(row['result']['value']['int'])==i;independent+=1
        flow.write_text(text.replace('await a63;','int a64=spawn add(await a63,1);await a64;'));run(new,'lower-flow',src,'--flow',flow,ok=False);reject+=1
    print(dict(canonical_wire=wire,actual_reports=reports,independent_semantic_groups=independent,rejections=reject,legacy_exact=compat,repeat_exact=repeat))
if __name__=='__main__':main(*sys.argv[1:])
