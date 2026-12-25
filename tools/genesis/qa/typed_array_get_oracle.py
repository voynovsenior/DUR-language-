#!/usr/bin/env python3
import itertools,json,subprocess,sys,tempfile
from pathlib import Path
MIN,MAX=-(1<<63),(1<<63)-1

def run(exe,*args,ok=True):
    p=subprocess.run([exe,'typed',*map(str,args)],capture_output=True,timeout=30)
    if ok: assert p.returncode==0,(args,p.stderr);return p.stdout
    assert p.returncode!=0 and not p.stdout,(args,p.stdout,p.stderr)

def main(new,old):
    counts=dict(vm=0,trap=0,index_once=0,native=0,prior_wire=0,prior_refusal=0,invalid=0,max_slots=0)
    with tempfile.TemporaryDirectory() as d:
        d=Path(d);src=d/'p.dur';ir=d/'p.durir';rec=d/'recover.dur'
        for s in ['int main(){return 42;}', 'int main(){int[3] a=[20,22,10];return a[0]+a[1];}', 'bool f(bool x){bool[2] a=[x,!x];return a[0];}int main(){if(f(true)){return 42;}else{return 0;}}','int main(){Option<int> x=Option<int>::Some(42);match(x){Option::Some(n)=>{return n;},_=>{return 0;}}}','int main(){mut int x=20;{x+=22;}return x;}']:
            src.write_text(s);assert run(new,'ir',src)==run(old,'ir',src);counts['prior_wire']+=1
        for length,reverse in itertools.product((1,2,3,8),(False,True)):
            values=[11*i-7 for i in range(length)]
            arms=['Option::Some(v)=>{return v;}','Option::None=>{return -999;}'];arms=arms[::-1] if reverse else arms
            source=f'int idx(int i){{return i;}}int f(int i){{int[{length}] a=['+','.join(map(str,values))+'];match(array_get(a,idx(i))){'+','.join(arms)+'}}int main(){return f(0);}'
            src.write_text(source);wire=run(new,'ir',src);ir.write_bytes(wire);rec.write_bytes(run(new,'recover',ir));run(old,'ir',src,ok=False);counts['prior_refusal']+=1
            for i in [MIN,-1,*range(length),length,MAX]:
                for file in (src,ir,rec):
                    r=json.loads(run(new,'run',file,'--function','f','--arg',i,'--trace',128,'--fuel',128));assert r['outcome']=='returned' and int(r['value']['int'])==(values[i] if 0<=i<length else -999);counts['vm']+=1
                    assert sum(e['function']=='idx' and e['pc']==0 and e['phase']=='before' for e in r['trace'])==1;counts['index_once']+=1
                    if length==8:counts['max_slots']+=1
        for reverse in (False,True):
            arms=['Option::Some(v)=>{return v;}','Option::None=>{return false;}'];arms=arms[::-1] if reverse else arms
            src.write_text('bool f(int i,bool b){bool[3] a=[b,!b,b];match(array_get(a,i)){'+','.join(arms)+'}}int main(){if(f(1,false)){return 42;}else{return 0;}}');ir.write_bytes(run(new,'ir',src));rec.write_bytes(run(new,'recover',ir))
            for i,b in itertools.product((MIN,-1,0,1,2,3,MAX),(True,False)):
                for file in (src,ir,rec):r=json.loads(run(new,'run',file,'--function','f','--arg',i,'--arg',str(b).lower()));assert r['value']=={'bool':([b,not b,b][i] if 0<=i<3 else False)};counts['vm']+=1
        cases=[('int idx(int n){return 1/n;}int f(int n){int[2] a=[9223372036854775807+1,1];match(array_get(a,idx(n))){Option::Some(v)=>{return v;},Option::None=>{return 42;}}}int main(){return 0;}',0,'overflow',0),('int idx(int n){return 1/n;}int f(int n){int[2] a=[1,2];match(array_get(a,idx(n))){Option::Some(v)=>{return v;},Option::None=>{return 42;}}}int main(){return 0;}',0,'division_by_zero',1),('int idx(int n){return n;}int f(int n){int[2] a=[1,2];match(array_get(a,idx(n))){Option::Some(v)=>{return v/0;},Option::None=>{return 9223372036854775807+1;}}}int main(){return 0;}',0,'division_by_zero',1),('int idx(int n){return n;}int f(int n){int[2] a=[1,2];match(array_get(a,idx(n))){Option::Some(v)=>{return v/0;},Option::None=>{return 9223372036854775807+1;}}}int main(){return 0;}',-1,'overflow',1)]
        for s,n,kind,used in cases:
            src.write_text(s);ir.write_bytes(run(new,'ir',src));rec.write_bytes(run(new,'recover',ir))
            for file in (src,ir,rec):r=json.loads(run(new,'run',file,'--function','f','--arg',n,'--trace',128));assert r['trap']['kind']==kind;assert sum(e['function']=='idx' and e['pc']==0 and e['phase']=='before' for e in r['trace'])==used;counts['trap']+=1
        src.write_text('int f(int i){int v=42;int[2] a=[1,2];match(array_get(a,i)){Option::Some(v)=>{return v;},Option::None=>{return v;}}}int main(){return f(2);}')
        for i,v in [(0,1),(1,2),(-1,42)]:r=json.loads(run(new,'run',src,'--function','f','--arg',i));assert int(r['value']['int'])==v;counts['vm']+=1
        src.write_text('int main(){int[1] a=[42];match(array_get(a,0)){Option::Some(_)=>{return a[0];},Option::None=>{return 0;}}}');assert json.loads(run(new,'run',src))['value']=={'int':'42'};counts['vm']+=1
        for i in (-1,0,2,3):
            src.write_text(f'int f(int i){{int[3] a=[10,20,42];match(array_get(a,i)){{Option::Some(v)=>{{return v;}},Option::None=>{{return -1;}}}}}}int main(){{return f({i});}}')
            for lang,cmd,suffix in [('c',['cc','-std=c11','-O2'],'c'),('rust',['rustc','--edition=2021','-O'],'rs')]:
                out=d/f'out.{suffix}';out.write_bytes(run(new,'convert',src,'--to',lang));exe=d/f'exe_{suffix}';subprocess.run(cmd+[str(out),'-o',str(exe)],check=True,capture_output=True,timeout=30);assert subprocess.check_output([exe],timeout=5).decode().strip()==str([10,20,42][i] if 0<=i<3 else -1);counts['native']+=1
        bad=['int f(int i){int[2] a=[1,2];return a[i];}int main(){return f(0);}','int main(){int[2] a=[1,2];match(array_get(a,true)){Option::Some(v)=>{return v;},Option::None=>{return 0;}}}','int main(){int[2] a=[1,2];match(array_get(a,0)){Option::Some(v)=>{return v;}}}','int main(){int[2] a=[1,2];match(array_get(a,0)){Option::Some(v)=>{return v;},_=>{return 0;}}}','int main(){int[2] a=[1,2];match(array_get(a,0)){Option::Some(v)=>{return v;},Option::None=>{return true;}}}','int main(){int[9] a=[1,2,3,4,5,6,7,8,9];match(array_get(a,0)){Option::Some(v)=>{return v;},Option::None=>{return 0;}}}','int main(){int[2] a=[1,2];match(array_get(a,0)){Option::Some(v)=>{return v;},Option::Some(v)=>{return v;},_=>{return 0;}}}','int main(){int[2] a=[1,2];match(array_get(a,0)){Option::Some(v)=>{int x=v;return x;},Option::None=>{return 0;}}}','int main(){int[2] a=[1,2];match(array_get([3,4],0)){Option::Some(v)=>{return v;},Option::None=>{return 0;}}}','int main(){mut int[2] a=[1,2];match(array_get(a,0)){Option::Some(v)=>{return v;},Option::None=>{return 0;}}}','int main(){int[2] a=[1,2];int genesis_array_get_index=0;match(array_get(a,0)){Option::Some(v)=>{return v;},Option::None=>{return 0;}}}','int main(){int[2] a=[1,2];match(array_get(a,0)){Option::Some(genesis_array_0_0)=>{return genesis_array_0_0;},Option::None=>{return 0;}}}']
        for s in bad:src.write_text(s);run(new,'ir',src,ok=False);counts['invalid']+=1
    print(counts)
if __name__=='__main__':main(*sys.argv[1:])
