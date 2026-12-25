#!/usr/bin/env python3
import itertools,json,re,subprocess,sys,tempfile
from pathlib import Path
MIN,MAX=-(1<<63),(1<<63)-1

def run(exe,*args,ok=True):
    p=subprocess.run([exe,'typed',*map(str,args)],capture_output=True,timeout=30)
    if ok: assert p.returncode==0,(args,p.stderr);return p.stdout
    assert p.returncode!=0 and not p.stdout,(args,p.stdout,p.stderr);return p.stderr.decode()

def main(new,old):
    c=dict(vm=0,trap=0,native=0,prior_wire=0,opened_refusals=0,ownership_refusal=0,other_invalid=0,max_depth=0)
    with tempfile.TemporaryDirectory() as d:
        d=Path(d);src=d/'p.dur';ir=d/'p.durir';rec=d/'recover.dur'
        for s in ['int main(){return 42;}','int f(int x){ref int p=ref x;return *p;}int main(){return f(42);}','int main(){mut int x=20;mut ref int p=mut ref x;*p=*p+22;return x;}','int main(){mut bool x=false;mut ref bool p=mut ref x;*p=!*p;if(x){return 42;}else{return 0;}}','int f(int n){if(n>=0&&n<=3){mut int x=0;for(int i in 0..n){x+=i;}return x;}else{return -1;}}int main(){return f(2);}']:
            src.write_text(s);assert run(new,'ir',src)==run(old,'ir',src);c['prior_wire']+=1
        bodies=[('ref int p=ref x;ref int q=ref p;return *p+*q;',lambda x:[2*x]),('mut int y=x;ref int p=ref y;ref int q=ref p;int old=*q;y=y+1;return old+y;',lambda x:[x+1,2*x+1]),('mut int y=x;mut ref int p=mut ref y;ref int q=ref p;int old=*q;*p=*p+1;return old+y;',lambda x:[x+1,2*x+1]),('mut int y=x;mut ref int p=mut ref y;ref int q=ref p;ref int r=ref q;int old=*r;*p=*p+1;return old+y;',lambda x:[x+1,2*x+1]),('mut int y=x;mut ref int p=mut ref y;ref int q=ref p;ref int r=ref p;return *q+*r;',lambda x:[2*x]),('mut int y=x;mut ref int p=mut ref y;ref int q=ref p;return *p+*q;',lambda x:[2*x]),('ref int a=ref x;ref int b=ref a;ref int c=ref b;ref int d=ref c;ref int e=ref d;return *e;',lambda x:[x]),('mut int y=x;mut ref int p=mut ref y;ref int q=ref p;int old=*q;*p=*p+1;ref int r=ref p;return *r+old;',lambda x:[x+1,2*x+1]),('mut int y=x;mut int z=1;mut ref int p=mut ref y;mut ref int q=mut ref z;ref int a=ref p;ref int b=ref q;int old=*a+*b;*p=*p+1;*q=*q+1;return old+y+z;',lambda x:[x+1,x+1,2*x+2,2*x+4])]
        for body,oracle in bodies:
            src.write_text('int f(int x){'+body+'}int main(){return f(1);}')
            wire=run(new,'ir',src);ir.write_bytes(wire);rec.write_bytes(run(new,'recover',ir));run(old,'ir',src,ok=False);c['opened_refusals']+=1
            for x in [MIN,-42,-1,0,1,42,MAX-1,MAX]:
                values=oracle(x)
                for file in (src,ir,rec):
                    result=json.loads(run(new,'run',file,'--function','f','--arg',x,'--trace',128));
                    if any(not MIN<=a<=MAX for a in values):assert result['trap']['kind']=='overflow';c['trap']+=1
                    else:assert int(result['value']['int'])==values[-1];c['vm']+=1
        src.write_text('bool f(bool b){mut bool x=b;mut ref bool p=mut ref x;ref bool q=ref p;ref bool r=ref q;bool old=*r;*p=!old;return x;}int main(){if(f(false)){return 42;}else{return 0;}}');ir.write_bytes(run(new,'ir',src));rec.write_bytes(run(new,'recover',ir));run(old,'ir',src,ok=False);c['opened_refusals']+=1
        for b in (True,False):
            for file in (src,ir,rec):r=json.loads(run(new,'run',file,'--function','f','--arg',str(b).lower()));assert r['value']=={'bool':not b};c['vm']+=1
        for x in (-7,0,42):
            src.write_text(f'int main(){{mut int x={x};mut ref int p=mut ref x;ref int q=ref p;ref int r=ref q;int old=*r;*p=*p+1;return old+x;}}')
            for lang,cmd,suffix in [('c',['cc','-std=c11','-O2'],'c'),('rust',['rustc','--edition=2021','-O'],'rs')]:
                out=d/f'out.{suffix}';out.write_bytes(run(new,'convert',src,'--to',lang));exe=d/f'exe_{suffix}';subprocess.run(cmd+[str(out),'-o',str(exe)],check=True,capture_output=True,timeout=30);assert subprocess.check_output([exe],timeout=5).decode().strip()==str(2*x+1);c['native']+=1
        conflicts=[('mut ref int p=mut ref x;ref int q=ref p;*p=42;return *q;',('*p','ref p')),('mut ref int p=mut ref x;ref int q=ref p;int y=x;return *q+y;',('x','ref p')),('ref int p=ref x;ref int q=ref p;x=42;return *q;',('x','ref p')),('mut ref int p=mut ref x;ref int q=ref p;ref int r=ref x;return *q+*r;',('ref x','ref p')),('mut ref int p=mut ref x;ref int q=ref p;ref int r=ref q;*p=42;return *r;',('*p','ref q'))]
        for body,expected in conflicts:
            source='int main(){mut int x=20;'+body+'}';src.write_text(source);e=run(new,'ir',src,ok=False);assert 'DUR-O002' in e and 'live loan' in e and 'conflicting access' in e
            ranges=re.findall(r'<source>:(\d+)\.\.(\d+):',e);assert len(ranges)==2 and tuple(source[int(a):int(b)] for a,b in ranges)==expected,(e,expected);c['ownership_refusal']+=1
        bad=['int main(){mut int x=21;mut ref int p=mut ref x;mut ref int q=mut ref p;*q=42;return x;}','int main(){int x=21;ref int p=ref x;ref int q=p;return *q;}','int main(){mut int x=21;ref int p=ref x;mut ref int q=mut ref p;return *q;}','int main(){mut int x=21;mut ref int p=mut ref x;ref int q=ref p;return q;}','int main(){int x=1;ref int p=ref x;{ref int q=ref p;int y=*q;}return *p;}','int f(ref int x){return *x;}int main(){int x=21;ref int p=ref x;ref int q=ref p;return f(q);}']
        for s in bad:src.write_text(s);run(new,'ir',src,ok=False);c['other_invalid']+=1
        good='int main(){int x=42;ref int a=ref x;ref int b=ref a;ref int c=ref b;ref int d=ref c;ref int e=ref d;return *e;}';src.write_text(good);assert json.loads(run(new,'run',src))['value']=={'int':'42'};c['max_depth']+=1
        src.write_text(good.replace('return *e;','ref int f=ref e;return *f;'));assert 'depth exceeds 4' in run(new,'ir',src,ok=False);c['other_invalid']+=1
    print(c)
if __name__=='__main__':main(*sys.argv[1:])
