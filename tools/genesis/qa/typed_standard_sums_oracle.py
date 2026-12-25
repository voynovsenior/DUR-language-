#!/usr/bin/env python3
import itertools,json,subprocess,sys,tempfile
from pathlib import Path
MIN,MAX=-(1<<63),(1<<63)-1

def run(exe,*args,ok=True):
    p=subprocess.run([exe,'typed',*map(str,args)],capture_output=True,timeout=30)
    if ok: assert p.returncode==0,(args,p.stderr);return p.stdout
    assert p.returncode!=0 and not p.stdout,(args,p.stdout,p.stderr)

def main(new,old):
    c=dict(vm=0,trap=0,native=0,prior_wire=0,prior_refusal=0,invalid=0,max_roots=0)
    with tempfile.TemporaryDirectory() as d:
        d=Path(d);src=d/'p.dur';ir=d/'p.durir';rec=d/'recover.dur'
        for s in ['int main(){return 42;}', 'enum E{A(int),B}int main(){E e=E::A(42);match(e){E::A(n)=>{return n;},_=>{return 0;}}}', 'enum E{A,B}int f(bool b){mut E x=E::A;if(b){x=E::A;}else{x=E::B;}match(x){E::A=>{return 42;},E::B=>{return 0;}}}int main(){return f(true);}', 'int main(){match(true){true=>{return 42;},false=>{return 0;}}}']:
            src.write_text(s);assert run(new,'ir',src)==run(old,'ir',src);c['prior_wire']+=1
        def value(t,b):return 'true' if t=='bool' and b else 'false' if t=='bool' else str(b)
        opts=[('Option<int>',[('None',None),('Some','int')]),('Option<bool>',[('None',None),('Some','bool')])]
        results=[(f'Result<{a},{b}>',[('Ok',a),('Err',b)]) for a,b in itertools.product(('int','bool'),repeat=2)]
        # Every standard shape, both constructor choices, every explicit pattern order or wildcard on the final omitted case.
        for ty,cases in opts+results:
            kind=ty.split('<')[0]
            for selected in (0,1):
                tag,t=cases[selected];ctor=f'{ty}::{tag}'+('('+value(t,42 if t=='int' else True)+')' if t else '')
                for reverse,wild in itertools.product((False,True),repeat=2):
                    order=list(reversed(range(2))) if reverse else list(range(2)); arms=[]
                    for i,j in enumerate(order):
                        tag2,t2=cases[j];label=f'{kind}::{tag2}'+('(v)' if t2 else '')
                        ret='v' if t2=='int' and j==selected else '42' if j==selected else '1/0'
                        if t2=='bool' and j==selected:ret='42' # separately exercise Bool return below
                        if wild and i==1:label='_';ret='42' if j==selected else '1/0'
                        arms.append(f'{label}=>{{return {ret};}}')
                    src.write_text(f'int main(){{{ty} item={ctor};match(item){{'+','.join(arms)+'}}')
                    wire=run(new,'ir',src);ir.write_bytes(wire);rec.write_bytes(run(new,'recover',ir));run(old,'ir',src,ok=False);c['prior_refusal']+=1
                    for p in (src,ir,rec):r=json.loads(run(new,'run',p));assert int(r['value']['int'])==42;c['vm']+=1
        # All dynamic selections, including checked overflow and unselected trap.
        for ty,initial,yes,no,matchbody in [
          ('Option<int>','Option<int>::None','Option<int>::Some(x+1)','Option<int>::None','Option::Some(n)=>{return n;},Option::None=>{return 42;}'),
          ('Result<int,bool>','Result<int,bool>::Err(false)','Result<int,bool>::Ok(x+1)','Result<int,bool>::Err(true)','Result::Ok(n)=>{return n;},Result::Err(flag)=>{return pick(flag);}')]:
            src.write_text(f'int choose(bool b,int x){{mut {ty} r={initial};if(b){{r={yes};}}else{{r={no};}}match(r){{{matchbody}}}}}int pick(bool b){{if(b){{return 42;}}else{{return 0;}}}}int main(){{return choose(true,41);}}')
            wire=run(new,'ir',src);ir.write_bytes(wire);rec.write_bytes(run(new,'recover',ir));run(old,'ir',src,ok=False);c['prior_refusal']+=1
            for b,x in itertools.product((False,True),(MIN,-2,-1,0,41,MAX)):
                for p in (src,ir,rec):
                    r=json.loads(run(new,'run',p,'--function','choose','--arg',str(b).lower(),'--arg',x))
                    if b and x==MAX:assert r['trap']['kind']=='overflow';c['trap']+=1
                    else:assert int(r['value']['int'])==(x+1 if b else 42);c['vm']+=1
            for lang,cmd,suffix in [('c',['cc','-std=c11','-O2'],'c'),('rust',['rustc','--edition=2021','-O'],'rs')]:
                f=d/f'out.{suffix}';f.write_bytes(run(new,'convert',src,'--to',lang));exe=d/f'exe_{suffix}';subprocess.run(cmd+[str(f),'-o',str(exe)],check=True,capture_output=True,timeout=30);assert subprocess.check_output([exe],timeout=5).decode().strip()=='42';c['native']+=1
        # Dynamic selection across every concrete shape (not only int/Bool examples).
        for ty,cases in opts+results:
            kind=ty.split('<')[0]
            def ctor(j):
                tag,t=cases[j]
                return f'{ty}::{tag}'+('(n)' if t=='int' else '(bit)' if t=='bool' else '')
            arms=[]
            for i,(tag,t) in enumerate(cases):
                pattern=f'{kind}::{tag}'+('(v)' if t else '')
                result='v' if t=='int' else 'pick(v)' if t=='bool' else '7'
                arms.append(f'{pattern}=>{{return {result}+{i*100};}}')
            src.write_text(f'int f(bool select,int n,bool bit){{mut {ty} x={ctor(0)};if(select){{x={ctor(1)};}}else{{x={ctor(0)};}}match(x){{'+','.join(arms)+'}}int pick(bool b){if(b){return 42;}else{return 0;}}int main(){return f(true,2,true);}')
            ir.write_bytes(run(new,'ir',src));rec.write_bytes(run(new,'recover',ir));run(old,'ir',src,ok=False);c['prior_refusal']+=1
            for flag,n,bit in itertools.product((False,True),(-7,0,42),(False,True)):
                case=cases[int(flag)][1];expected=(n if case=='int' else 42 if case=='bool' and bit else 0 if case=='bool' else 7)+int(flag)*100
                for p in (src,ir,rec):
                    result=json.loads(run(new,'run',p,'--function','f','--arg',str(flag).lower(),'--arg',n,'--arg',str(bit).lower()))
                    assert int(result['value']['int'])==expected,(ty,flag,n,bit,result);c['vm']+=1
        # Bool payload isn't converted into integer truthiness.
        src.write_text('bool f(bool b){Option<bool> x=Option<bool>::Some(b);match(x){Option::Some(v)=>{return v;},Option::None=>{return false;}}}int main(){if(f(true)){return 42;}else{return 0;}}')
        for b in (True,False):r=json.loads(run(new,'run',src,'--function','f','--arg',str(b).lower()));assert r['value']=={'bool':b};c['vm']+=1
        # Initial constructor trap occurs even if overwritten by selecting if.
        src.write_text('int f(int x){mut Option<int> r=Option<int>::Some(1/x);if(true){r=Option<int>::None;}else{r=Option<int>::Some(42);}match(r){Option::Some(n)=>{return n;},_=>{return 42;}}}int main(){return f(1);}')
        r=json.loads(run(new,'run',src,'--function','f','--arg',0));assert r['trap']['kind']=='division_by_zero';c['trap']+=1
        bad=['int main(){Option<int> x=Option<bool>::Some(true);match(x){Option::Some(n)=>{return n;},_=>{return 0;}}}','int main(){Option<int> x=Option<int>::None;match(x){Option::Some(n)=>{return n;}}}','int main(){Option<int> x=Option<int>::None;match(x){Option::Some(n)=>{return n;},Option::Some(n)=>{return n;},_=>{return 0;}}}','int main(){Option<int> x=Option<int>::None;match(x){Option::None(n)=>{return n;},_=>{return 0;}}}','int main(){Option<int> x=Option<int>::None;match(x){Result::Err(n)=>{return 0;},_=>{return 0;}}}','int main(){Result<int,bool> x=Result<int,bool>::Ok(42);match(x){Result::Ok(n)=>{return n;},Result::Err(b)=>{return b;}}}','Option<int> f(){return Option<int>::Some(42);}int main(){Option<int> x=f();match(x){Option::Some(n)=>{return n;},_=>{return 0;}}}','int main(){Option<Option<int>> x=Option<Option<int>>::None;match(x){_=>{return 42;}}}','int main(){int a=1;Option<int> x=Option<int>::None;match(x){_=>{return a;}}}','int main(){mut Option<int> x=Option<int>::Some(1);match(x){_=>{return 42;}}}','int main(){Option<int> x=Option<int>::None;match(x){_=>{int a=42;return a;}}}','int main(){auto x=Option<int>::Some(42);match(x){Option::Some(n)=>{return n;},_=>{return 0;}}}','int main(){Option<int> x=Option<int>::Some(42);Option<int> y=Option<int>::None;match(x){Option::Some(n)=>{return n;},_=>{return 0;}}}']
        for s in bad:src.write_text(s);run(new,'ir',src,ok=False);c['invalid']+=1
        module=''.join(f'int f{i}(){{Option<int> x=Option<int>::Some({i});match(x){{Option::Some(n)=>{{return n;}},_=>{{return 0;}}}}}}' for i in range(8))+'int main(){return f7();}'
        src.write_text(module);assert json.loads(run(new,'run',src))['value']=={'int':'7'};c['max_roots']+=1
        src.write_text(module+'int f8(){Option<int> x=Option<int>::None;match(x){_=>{return 0;}}}');run(new,'ir',src,ok=False);c['invalid']+=1
    print(c)
if __name__=='__main__':main(*sys.argv[1:])
