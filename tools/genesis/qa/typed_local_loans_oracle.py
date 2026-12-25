#!/usr/bin/env python3
import itertools,json,re,subprocess,sys,tempfile
from pathlib import Path
MIN,MAX=-(1<<63),(1<<63)-1

def run(exe,*args,ok=True):
    p=subprocess.run([exe,'typed',*map(str,args)],capture_output=True,timeout=30)
    if ok: assert p.returncode==0,(args,p.stderr);return p.stdout
    assert p.returncode!=0 and not p.stdout,(args,p.stdout,p.stderr);return p.stderr.decode()

def main(new,old):
    c=dict(vm=0,trap=0,native=0,prior_wire=0,prior_refusal=0,ownership_refusal=0,other_invalid=0,max_loans=0)
    with tempfile.TemporaryDirectory() as d:
        d=Path(d);src=d/'p.dur';ir=d/'p.durir';rec=d/'recover.dur'
        for s in ['int main(){return 42;}', 'int main(){mut int x=20;{x+=22;}return x;}', 'int main(){mut int x=0;for(int i in 0..4){x+=i;}return x;}', 'int f(int i){int[2] a=[20,42];match(array_get(a,i)){Option::Some(v)=>{return v;},Option::None=>{return 0;}}}int main(){return f(1);}','int f(int n){if(n>=0&&n<=3){mut int x=0;for(int i in 0..n){x+=i;}return x;}else{return -1;}}int main(){return f(1);}']:
            src.write_text(s);assert run(new,'ir',src)==run(old,'ir',src);c['prior_wire']+=1
        bodies=[('ref int p=ref x;ref int q=ref x;return *p+*q;',lambda x:[2*x]),('mut int y=x;mut ref int p=mut ref y;*p=*p+1;int old=*p;mut ref int q=mut ref y;*q=*q+old;return y;',lambda x:[x+1,2*(x+1)]),('mut int y=x;ref int p=ref y;int old=*p;y=y+1;return old+y;',lambda x:[x+1,2*x+1]),('mut int y=x;mut int z=1;mut ref int a=mut ref y;mut ref int b=mut ref z;*a=*a+1;*b=*b+*a;return y+z;',lambda x:[x+1,x+2,2*x+3])]
        for body,oracle in bodies:
            src.write_text('int f(int x){'+body+'}int main(){return f(1);}')
            wire=run(new,'ir',src);ir.write_bytes(wire);rec.write_bytes(run(new,'recover',ir));run(old,'ir',src,ok=False);c['prior_refusal']+=1
            for x in [MIN,-42,-1,0,1,42,MAX-1,MAX]:
                values=oracle(x)
                for file in (src,ir,rec):
                    result=json.loads(run(new,'run',file,'--function','f','--arg',x,'--trace',128));
                    if any(not MIN<=a<=MAX for a in values):assert result['trap']['kind']=='overflow';c['trap']+=1
                    else:assert int(result['value']['int'])==values[-1];c['vm']+=1
        src.write_text('bool f(bool b){mut bool x=b;mut ref bool p=mut ref x;*p=!*p;ref bool q=ref x;return *q;}int main(){if(f(false)){return 42;}else{return 0;}}');ir.write_bytes(run(new,'ir',src));rec.write_bytes(run(new,'recover',ir));run(old,'ir',src,ok=False);c['prior_refusal']+=1
        for b in (True,False):
            for file in (src,ir,rec):r=json.loads(run(new,'run',file,'--function','f','--arg',str(b).lower()));assert r['value']=={'bool':not b};c['vm']+=1
        # Terminal branch reads exact live alias; branch containing trap is lazy.
        src.write_text('int f(int x,bool b){ref int p=ref x;if(b){return *p+1;}else{return 42;}}int main(){return f(1,true);}')
        for x,b in itertools.product((MIN,0,42,MAX),(True,False)):
            r=json.loads(run(new,'run',src,'--function','f','--arg',x,'--arg',str(b).lower()))
            if b and x==MAX:assert r['trap']['kind']=='overflow';c['trap']+=1
            else:assert int(r['value']['int'])==(x+1 if b else 42);c['vm']+=1
        src.write_text('int f(int x){mut int y=x;mut ref int p=mut ref y;*p=*p+1;int unused=1/0;return y;}int main(){return 0;}')
        for x,kind in [(MAX,'overflow'),(0,'division_by_zero')]:r=json.loads(run(new,'run',src,'--function','f','--arg',x));assert r['trap']['kind']==kind;c['trap']+=1
        for x in (-7,0,42):
            src.write_text(f'int main(){{mut int x={x};mut ref int p=mut ref x;*p=*p+1;int old=*p;mut ref int q=mut ref x;*q=*q+old;return x;}}')
            for lang,cmd,suffix in [('c',['cc','-std=c11','-O2'],'c'),('rust',['rustc','--edition=2021','-O'],'rs')]:
                out=d/f'out.{suffix}';out.write_bytes(run(new,'convert',src,'--to',lang));exe=d/f'exe_{suffix}';subprocess.run(cmd+[str(out),'-o',str(exe)],check=True,capture_output=True,timeout=30);assert subprocess.check_output([exe],timeout=5).decode().strip()==str(2*(x+1));c['native']+=1
        conflicts=['ref int p=ref x;x=42;return *p;','mut ref int p=mut ref x;int read=x;return *p+read;','mut ref int p=mut ref x;mut ref int q=mut ref x;return *p+*q;','ref int p=ref x;mut ref int q=mut ref x;return *p+*q;','mut ref int p=mut ref x;x=42;return *p;']
        expected_ranges=[('x','ref x'),('x','mut ref x'),('mut ref x','mut ref x'),('mut ref x','ref x'),('x','mut ref x')]
        for body,expected in zip(conflicts,expected_ranges):
            source='int main(){mut int x=21;'+body+'}';src.write_text(source);e=run(new,'ir',src,ok=False)
            assert 'DUR-O002' in e and 'conflicting access' in e and 'live loan' in e
            ranges=re.findall(r'<source>:(\d+)\.\.(\d+):',e)
            assert len(ranges)==2 and tuple(source[int(a):int(b)] for a,b in ranges)==expected,(e,expected)
            assert int(ranges[0][0])>int(ranges[1][0]),e
            c['ownership_refusal']+=1
        bad=['int main(){mut int x=1;mut ref int p=mut ref x;mut ref int q=mut ref p;return *q;}','int main(){int x=1;mut ref int p=mut ref x;return *p;}','int main(){int x=1;ref int p=ref x;*p=42;return x;}','int main(){int x=1;ref bool p=ref x;return 0;}','int f(ref int x){return *x;}int main(){int x=1;ref int p=ref x;return f(p);}','int main(){int x=1;ref int p=ref x;return p;}','int main(){mut int x=1;mut int y=2;mut mut ref int p=mut ref x;p=mut ref y;return *p;}','int main(){int x=1;{ref int p=ref x;int y=*p;}return *p;}','int main(){int x=1;ref int p=ref x;auto y=*p;return y;}','int main(){int x=1;ref int p=ref x;Option<int> y=Option<int>::Some(*p);match(y){_=>{return 42;}}}']
        for s in bad:src.write_text(s);run(new,'ir',src,ok=False);c['other_invalid']+=1
        def many(n):return 'int f(int x){'+''.join(f'ref int p{i}=ref x;' for i in range(n))+'return *p0;}int main(){return f(42);}'
        src.write_text(many(16));assert json.loads(run(new,'run',src))['value']=={'int':'42'};c['max_loans']+=1
        src.write_text(many(17));assert 'limit' in run(new,'ir',src,ok=False);c['other_invalid']+=1
        def module(n):return ''.join(f'int f{i}(int x){{'+''.join(f'ref int p{j}=ref x;' for j in range(16))+'return *p0;}' for i in range(n))+'int main(){return f0(42);}'
        src.write_text(module(2));assert json.loads(run(new,'run',src))['value']=={'int':'42'};c['max_loans']+=1
        src.write_text(module(3));assert 'limit' in run(new,'ir',src,ok=False);c['other_invalid']+=1
    print(c)
if __name__=='__main__':main(*sys.argv[1:])
