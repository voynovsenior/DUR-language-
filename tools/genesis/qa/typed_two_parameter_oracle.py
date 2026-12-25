"""Finite two-parameter generic specialization qualification over actual VM/C/Rust."""
import itertools,json,os,subprocess,sys,tempfile
from pathlib import Path

def main(new,old):
    new,old=map(lambda p:Path(p).resolve(),(new,old))
    def invoke(compiler,*args,ok=True):
        p=subprocess.run([compiler,'typed',*args],capture_output=True,timeout=15)
        if ok:assert p.returncode==0,(args,p.stderr.decode())
        else:assert p.returncode!=0,(args,p.stdout.decode())
        return p.stdout
    def val(compiler,path,name,args):
        flags=['run',str(path),'--function',name]
        for x in args:flags+=['--arg',str(x).lower()]
        report=json.loads(invoke(compiler,*flags));assert report['outcome']=='returned',report
        return report['value']
    old_sources=[
        'int main(){return 42;}',
        'T id<T>(T a){return a;} int main(){return id::<int>(42);}',
        'T id<T>(T a){return a;} int main(){if(id::<bool>(true)){return id::<int>(42);}else{return 0;}}',
        'T choose<T>(bool f,T a,T b){if(f){return a;}else{return b;}} int main(){return choose::<int>(false,1,42);}',
        'T id<T>(T a){T x=a;return x;} U wrap<U>(U a){int n=id::<int>(42);return a;} int main(){if(wrap::<bool>(true)){return 42;}else{return 0;}}',
        'T id<T>(T a){return a;} bool f(){return id::<bool>(false);} int main(){if(f()){return 0;}else{return id::<int>(42);}}',
        'int add(int a,int b){return a+b;} int main(){return add(20,22);}',
        'int main(){mut int x=20;x=x+22;return x;}']
    values={'bool':(False,True),'int':(-2**63,-1,0,42,2**63-1)}
    tags={'bool':'bool','int':'i64'}
    cases=0;native=0;main_cases=0;old_count=0;refusals=0
    with tempfile.TemporaryDirectory() as td:
        root=Path(td);src=root/'sample.dur'
        for s in old_sources:
            src.write_text(s);assert invoke(new,'ir',str(src))==invoke(old,'ir',str(src)),s;old_count+=1
        for result in ('A','B'):
            helpers='\n'.join(f'{a if result=="A" else b} f_{tags[a]}_{tags[b]}({a} a,{b} b){{return pick::<{a},{b}>(a,b);}}' for a,b in itertools.product(values,repeat=2))
            src.write_text(f'{result} pick<A,B>(A a,B b){{A x=a;B y=b;return {"x" if result=="A" else "y"};}}\n'+helpers+'\nint main(){return 0;}')
            wire=invoke(new,'ir',str(src))
            assert wire==invoke(new,'ir',str(src))
            irfile=root/'sample.durir';irfile.write_bytes(wire)
            for a,b in itertools.product(values,repeat=2):
                typ=a if result=='A' else b
                name=f'pick__genesis_{tags[a]}_{tags[b]}'
                for x,y in itertools.product(values[a],values[b]):
                    v=x if result=='A' else y
                    expected={'bool':v} if typ=='bool' else {'int':str(v)}
                    assert val(new,src,name,(x,y))==expected
                    assert val(new,irfile,name,(x,y))==expected
                    cases+=2
                wrongx=0 if a=='bool' else True
                wrongy=0 if b=='bool' else True
                invoke(new,'run',str(src),'--function',name,'--arg',str(wrongx).lower(),'--arg',str(values[b][0]).lower(),ok=False);refusals+=1
                invoke(new,'run',str(src),'--function',name,'--arg',str(values[a][0]).lower(),'--arg',str(wrongy).lower(),ok=False);refusals+=1
            # Actual independent native C and Rust source execution over each concrete pair.
            for a,b,flag in itertools.product(values,values,(False,True)):
                x,y=values[a][-1],values[b][0]
                chosen=x if result=='A' else y
                term=f'pick::<{a},{b}>({str(x).lower()},{str(y).lower()})'
                # Source literal MIN is parser-special; use zero-minus expression for lenient syntax.
                term=term.replace(str(-2**63),'(-9223372036854775807-1)')
                typ=a if result=='A' else b
                if typ=='bool':
                    body=f'if({term}){{return 1;}}else{{return 0;}}';wanted=int(chosen)
                else:body=f'return {term};';wanted=int(chosen)
                # Select all four choices in ordinary helper functions even if not reached.
                src.write_text(f'{result} pick<A,B>(A a,B b){{A x=a;B y=b;return {"x" if result=="A" else "y"};}}\n'+helpers+'\nint main(){'+(body if flag else 'if(false){return 9;}else{'+body+'}')+'}')
                assert val(new,src,'main',())=={'int':str(wanted)};main_cases+=1
                for lang,cmd,suffix in [('c',['cc','-std=c11','-O2'],'c'),('rust',['rustc','--edition=2021','-O'],'rs')]:
                    text=invoke(new,'convert',str(src),'--to',lang)
                    f=root/f'out.{suffix}';f.write_bytes(text);exe=root/f'exe_{suffix}'
                    subprocess.run(cmd+[str(f),'-o',str(exe)],check=True,capture_output=True,timeout=30)
                    out=subprocess.check_output([exe],timeout=5).decode().strip()
                    assert out==str(wanted),(a,b,result,lang,wanted,out)
                    native+=1
        print(f'{cases} direct source/IR VM outcomes; {main_cases} main VM outcomes; {native} native C11/Rust outcomes; {old_count} exact prior wire comparisons; {refusals} wrong-argument runtime refusals')
if __name__=='__main__':main(*sys.argv[1:])
