#!/usr/bin/env python3
import itertools,json,subprocess,sys,tempfile
from pathlib import Path
MIN,MAX=-(1<<63),(1<<63)-1

def run(exe,*args,ok=True):
    p=subprocess.run([exe,'typed',*map(str,args)],capture_output=True,timeout=30)
    if ok: assert p.returncode==0,(args,p.stderr);return p.stdout
    assert p.returncode!=0 and not p.stdout,(args,p.stdout,p.stderr)

def main(new,old):
    c=dict(vm=0,trap=0,selected_helpers=0,native=0,prior_wire=0,prior_refusal=0,invalid=0,max_iterations=0)
    with tempfile.TemporaryDirectory() as d:
        d=Path(d);src=d/'p.dur';ir=d/'p.durir';rec=d/'recover.dur'
        for s in ['int main(){return 42;}', 'int main(){mut int x=0;for(int i in 0..32){x+=i;}return x;}', 'int main(){mut int x=20;{x+=22;}return x;}','int f(int i){int[2] a=[20,42];match(array_get(a,i)){Option::Some(v)=>{return v;},Option::None=>{return 0;}}}int main(){return f(1);}']:
            src.write_text(s);assert run(new,'ir',src)==run(old,'ir',src);c['prior_wire']+=1
        def module(k,mainn=2,mainx=0):
            return f'int f(int n,int x){{if(n>=0&&n<={k}){{mut int total=x;for(int i in 0..n){{total+=i;total+=1;}}return total;}}else{{return -999;}}}}int main(){{return f({mainn},{mainx});}}'
        for k in (1,2,7):
            src.write_text(module(k));wire=run(new,'ir',src);ir.write_bytes(wire);rec.write_bytes(run(new,'recover',ir));run(old,'ir',src,ok=False);c['prior_refusal']+=1
            for n,x in itertools.product((MIN,-1,*range(k+1),k+1,MAX),(MIN,-1,0,42,MAX-1,MAX)):
                for file in (src,ir,rec):
                    r=json.loads(run(new,'run',file,'--function','f','--arg',n,'--arg',x,'--trace',4096,'--fuel',65536))
                    valid=0<=n<=k
                    entries=[e for e in r['trace'] if e['function'].startswith('dur_genesis_guarded_range_') and e['pc']==0 and e['phase']=='before'];assert len(entries)==int(valid);c['selected_helpers']+=1
                    if valid:assert entries[0]['function'].endswith('_'+str(n))
                    expected=x+n*(n+1)//2 if valid else -999
                    if not MIN<=expected<=MAX:assert r['trap']['kind']=='overflow';c['trap']+=1
                    else:assert int(r['value']['int'])==expected;c['vm']+=1
                    if n==k:c['max_iterations']+=1
        # Guard false bypasses true prefix entirely; true zero still evaluates it.
        src.write_text('int f(int n,int x){if(n>=0&&n<=7){mut int total=1/x;for(int i in 0..n){total+=i;}return total;}else{return 42;}}int main(){return 0;}')
        for n in (-1,0,8):
            r=json.loads(run(new,'run',src,'--function','f','--arg',n,'--arg',0));
            if n==0:assert r['trap']['kind']=='division_by_zero';c['trap']+=1
            else:assert r['value']=={'int':'42'};c['vm']+=1
        src.write_text('bool f(int n){if(n>=0&&n<=7){mut bool b=false;for(int i in 0..n){b=!b;}return b;}else{return false;}}int main(){if(f(3)){return 42;}else{return 0;}}')
        for n in range(-1,9):r=json.loads(run(new,'run',src,'--function','f','--arg',n));assert r['value']=={'bool':0<=n<=7 and n%2==1};c['vm']+=1
        for n in (-1,0,4,7,8):
            src.write_text(module(7,n,14))
            for lang,cmd,suffix in [('c',['cc','-std=c11','-O2'],'c'),('rust',['rustc','--edition=2021','-O'],'rs')]:
                out=d/f'out.{suffix}';out.write_bytes(run(new,'convert',src,'--to',lang));exe=d/f'exe_{suffix}';subprocess.run(cmd+[str(out),'-o',str(exe)],check=True,capture_output=True,timeout=30);assert subprocess.check_output([exe],timeout=5).decode().strip()==str(14+n*(n+1)//2 if 0<=n<=7 else -999);c['native']+=1
        bad=[module(8),module(0),module(-1),module(7).replace('n>=0','n>0'),module(7).replace('n<=7','n<7'),module(7).replace('0..n','1..n'),module(7).replace('0..n','0..n+1'),module(7).replace('mut int total=x;','int n=8;mut int total=x;'),module(7).replace('return -999;','int a=0;return a;'),module(7).replace('total+=i;','total+=step(i);')+'int step(int x){return x;}',module(7).replace('for(int i in 0..n){total+=i;total+=1;}','for(int i in 0..n){total+=i;}for(int j in 0..n){total+=j;}'),module(7).replace('int f(int n,int x){','int f(int n,int x){int a=0;'), 'int f(int n){mut int x=0;for(int i in 0..n){x+=i;}return x;}int main(){return f(3);}','int f(int n,int m){if(n>=0&&m<=7){mut int x=0;for(int i in 0..n){x+=i;}return x;}else{return 0;}}int main(){return f(1,1);}']
        for s in bad:src.write_text(s);run(new,'ir',src,ok=False);c['invalid']+=1
    print(c)
if __name__=='__main__':main(*sys.argv[1:])
