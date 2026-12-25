#!/usr/bin/env python3
import itertools,json,subprocess,sys,tempfile
from pathlib import Path
MIN,MAX=-(1<<63),(1<<63)-1

def run(exe,*args,ok=True):
    p=subprocess.run([exe,'typed',*map(str,args)],capture_output=True,timeout=30)
    if ok: assert p.returncode==0,(args,p.stderr);return p.stdout
    assert p.returncode!=0 and not p.stdout,(args,p.stdout,p.stderr)

def main(new,old,scoped_loans=None):
    assert scoped_loans in (None,"--allow-scoped-loans")
    c=dict(vm=0,trap=0,native=0,prior_wire=0,prior_refusal=0,invalid=0,bounds=0)
    with tempfile.TemporaryDirectory() as d:
        d=Path(d);src=d/'p.dur';ir=d/'p.durir';rec=d/'recover.dur'
        for s in ['int main(){return 42;}', 'int main(){mut int x=20;x+=22;return x;}', 'int main(){mut int total=0;for(int i in 1..4){total+=i;}return total;}', 'int main(){match(42){42=>{return 42;},_=>{return 0;}}}', 'int main(){Option<int> x=Option<int>::Some(42);match(x){Option::Some(n)=>{return n;},_=>{return 0;}}}']:
            src.write_text(s);assert run(new,'ir',src)==run(old,'ir',src);c['prior_wire']+=1
        def module(mainarg):return 'int f(int x){mut int y=0;{int x=x+1;y=x;}{mut int x=20;{int x=x+1;y+=x;}x+=1;y+=x;}return y+x;}int main(){return f('+str(mainarg)+');}'
        src.write_text(module(0));wire=run(new,'ir',src);ir.write_bytes(wire);rec.write_bytes(run(new,'recover',ir));run(old,'ir',src,ok=False);c['prior_refusal']+=1
        for x in (MIN,-42,-1,0,1,42,MAX-42,MAX-22,MAX-1,MAX):
            # Exact source evaluation order: x+1, mutable y+=21, y+=21, final y+x.
            seq=[x+1,x+22,x+43,2*x+43]
            for p in (src,ir,rec):
                outcome=json.loads(run(new,'run',p,'--function','f','--arg',x,'--trace',128,'--fuel',128))
                if any(not MIN<=n<=MAX for n in seq):assert outcome['trap']['kind']=='overflow';c['trap']+=1
                else:assert int(outcome['value']['int'])==seq[-1];c['vm']+=1
        for a,b in itertools.product((False,True),(-42,0,42)):
            src.write_text(f'int f(int x,bool b){{int y=1;{{bool b=!b;int x=x+1;{{int y=x;}}}} {{int y=x+1;if(b){{return y;}}else{{return x;}}}}}}int main(){{return f({b},{str(a).lower()});}}')
            wire=run(new,'ir',src);ir.write_bytes(wire);rec.write_bytes(run(new,'recover',ir));run(old,'ir',src,ok=False);c['prior_refusal']+=1
            for p in (src,ir,rec):r=json.loads(run(new,'run',p));assert int(r['value']['int'])==(b+1 if a else b);c['vm']+=1
        # Multiple mutable bindings with the same spelling; assignments target
        # the currently visible lexical cell and never the outer one.
        src.write_text('int f(int base){mut int x=base;mut int total=0;{mut int x=x+1;x+=2;total=x;{mut int x=x+3;x+=4;total+=x;}total+=x;}x+=5;return total+x;}int main(){return f(0);}')
        ir.write_bytes(run(new,'ir',src));rec.write_bytes(run(new,'recover',ir));run(old,'ir',src,ok=False);c['prior_refusal']+=1
        for x in (MIN,-100,-1,0,1,100,MAX-10,MAX):
            ordered=[x+1,x+3,x+6,x+10,2*x+13,3*x+16,x+5,4*x+21]
            for p in (src,ir,rec):
                result=json.loads(run(new,'run',p,'--function','f','--arg',x))
                if any(not MIN<=n<=MAX for n in ordered):assert result['trap']['kind']=='overflow';c['trap']+=1
                else: assert int(result['value']['int'])==ordered[-1];c['vm']+=1
        # Same spelling in separate scopes, collision with generated names, and eager unused trap.
        for s,expected in [('int main(){{int x=1;}{int x=2;}int x=42;return x;}',42),('int main(){int dur_genesis_scope_0=20;mut int x=0;{int x=42;}{int a=dur_genesis_scope_0+22;x=a;}return x;}',42),('int f(int x){{int unused=1/x;}return 42;}int main(){return f(1);}',42),('int main(){mut int x=20;{x+=22;}return x;}',42)]:
            src.write_text(s);w=run(new,'ir',src);ir.write_bytes(w);rec.write_bytes(run(new,'recover',ir));
            for p in (src,ir,rec):r=json.loads(run(new,'run',p));assert int(r['value']['int'])==expected;c['vm']+=1
        src.write_text('int f(int x){{int unused=1/x;}return 42;}int main(){return f(1);}')
        r=json.loads(run(new,'run',src,'--function','f','--arg',0));assert r['trap']['kind']=='division_by_zero';c['trap']+=1
        # Ordered first fault: outer initialization trap before discarded block expression.
        src.write_text('int f(int x){int a=1/x;{int b=9223372036854775807+1;}return 0;}int main(){return 0;}')
        for x,kind in [(0,'division_by_zero'),(1,'overflow')]:r=json.loads(run(new,'run',src,'--function','f','--arg',x));assert r['trap']['kind']==kind;c['trap']+=1
        for x in (-7,0,42):
            src.write_text(module(x))
            for lang,cmd,suffix in [('c',['cc','-std=c11','-O2'],'c'),('rust',['rustc','--edition=2021','-O'],'rs')]:
                f=d/f'out.{suffix}';f.write_bytes(run(new,'convert',src,'--to',lang));exe=d/f'exe_{suffix}';subprocess.run(cmd+[str(f),'-o',str(exe)],check=True,capture_output=True,timeout=30);assert subprocess.check_output([exe],timeout=5).decode().strip()==str(2*x+43);c['native']+=1
        bad=['int main(){{int x=42;}return x;}','int main(){int x=1;{x=2;}return x;}','int main(){{int x=1;int x=2;}return 42;}','int main(){{auto x=42;}return 0;}','int main(){{return 42;}return 0;}','int main(){{mut int x=1;while(x<3){x+=1;}}return 42;}','int main(){{int x=1;ref int v=ref x;}return 42;}','int main(){{int x=1;}if(true){{return 42;}}else{return 0;}}','int main(){'+'{'*5+'int x=1;'+'}'*5+'return 42;}','int main(){'+('{}'*9)+'return 42;}','int main(){'+''.join(f'int x{i}=0;' for i in range(65))+'{}return 42;}', 'int main(){mut int x=0;{'+('x+=1;'*128)+'}return x;}']
        if scoped_loans == '--allow-scoped-loans':
            admitted='int main(){{int x=1;ref int v=ref x;}return 42;}'
            bad.remove(admitted);bad.append('int main(){{int x=1;ref int v=ref x;}return *v;}')
            src.write_text(admitted);run(old,'ir',src,ok=False);c['prior_refusal']+=1
            ir.write_bytes(run(new,'ir',src));rec.write_bytes(run(new,'recover',ir))
            for path in (src,ir,rec):
                assert int(json.loads(run(new,'run',path))['value']['int'])==42;c['vm']+=1
        for s in bad:src.write_text(s);run(new,'ir',src,ok=False);c['invalid']+=1
        for s,result in [('int main(){'+('{}'*8)+'return 42;}',42),('int main(){{{{{int x=1;}}}}return 42;}',42),('int main(){'+''.join(f'int x{i}=0;' for i in range(64))+'{}return 42;}',42),('int main(){mut int x=0;{'+('x+=1;'*125)+'}return x;}',125)]:
            src.write_text(s);assert int(json.loads(run(new,'run',src))['value']['int'])==result;c['bounds']+=1
    print(c)
if __name__=='__main__':main(*sys.argv[1:])
