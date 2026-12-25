"""Finite empty-marker admission, exact prior IR and actual native export checks."""
import itertools,json,subprocess,sys,tempfile
from pathlib import Path
def main(new,old):
    new,old=map(lambda p:Path(p).resolve(),(new,old))
    def run(c,*args,ok=True):
        p=subprocess.run([c,'typed',*args],capture_output=True,timeout=15)
        assert (p.returncode==0)==ok,(args,p.stderr,p.stdout)
        return p.stdout
    def val(c,p,name,args):
        flags=['run',str(p),'--function',name]
        for x in args:flags+=['--arg',str(x).lower()]
        report=json.loads(run(c,*flags));assert report['outcome']=='returned'
        return report['value']
    values={'bool':(False,True),'int':(-2**63,-1,0,42,2**63-1)}
    old_sources=[
        'int main(){return 42;}',
        'T keep<T>(T a){return a;} int main(){return keep::<int>(42);}',
        'T keep<T>(T a){return a;} int main(){if(keep::<bool>(true)){return keep::<int>(42);}else{return 0;}}',
        'A first<A,B>(A a,B b){return a;} int main(){if(first::<bool,int>(true,0)){return first::<int,bool>(42,false);}else{return 0;}}',
        'int main(){mut int x=20;x=x+22;return x;}']
    direct=native=negative=compat=oldrefused=0
    with tempfile.TemporaryDirectory() as td:
        root=Path(td);src=root/'sample.dur'
        for s in old_sources:
            src.write_text(s);assert run(new,'ir',str(src))==run(old,'ir',str(src));compat+=1
        for a,b,returned in itertools.product(values,values,('A','B')):
            tag_a='Num' if a=='int' else 'Flag';tag_b='Num' if b=='int' else 'Flag'
            markers='trait Num{} impl Num for int{} trait Flag{} impl Flag for bool{}' if a!=b else f'trait {tag_a}{{}} impl {tag_a} for {a}{{}}'
            generic=f'{returned} pick<A:{tag_a},B:{tag_b}>(A a,B b){{return {"a" if returned=="A" else "b"};}}'
            typ=a if returned=='A' else b
            call=f'pick::<{a},{b}>({str(values[a][-1]).lower()},{str(values[b][0]).lower()})'.replace(str(-2**63),'(-9223372036854775807-1)')
            chosen=values[a][-1] if returned=='A' else values[b][0]
            body=f'if({call}){{return 1;}}else{{return 0;}}' if typ=='bool' else f'return {call};'
            src.write_text(markers+generic+'int main(){'+body+'}')
            wire=run(new,'ir',str(src));assert wire==run(new,'ir',str(src))
            run(old,'ir',str(src),ok=False);oldrefused+=1
            ir=root/'sample.durir';ir.write_bytes(wire)
            for x,y in itertools.product(values[a],values[b]):
                v=x if returned=='A' else y
                expect={'bool':v} if typ=='bool' else {'int':str(v)}
                for p in (src,ir):
                    assert val(new,p,'pick',(x,y))==expect;direct+=1
            for lang,cmd,suffix in [('c',['cc','-std=c11','-O2'],'c'),('rust',['rustc','--edition=2021','-O'],'rs')]:
                f=root/f'out.{suffix}';f.write_bytes(run(new,'convert',str(src),'--to',lang));exe=root/f'exe_{suffix}'
                subprocess.run(cmd+[str(f),'-o',str(exe)],check=True,capture_output=True,timeout=30)
                assert subprocess.check_output([exe],timeout=5).decode().strip()==str(int(chosen));native+=1
            # The wrong marker actual scalar must never be accepted.
            mismatch='bool' if a=='int' else 'int';wrong='true' if mismatch=='bool' else '42'
            alternate=generic+f'int main(){{'+(f'if(pick::<{mismatch},{b}>({wrong},{str(values[b][-1]).lower()})){{return 1;}}else{{return 0;}}' if (mismatch if returned=='A' else b)=='bool' else f'return pick::<{mismatch},{b}>({wrong},{str(values[b][-1]).lower()});')+'}'
            src.write_text(markers+alternate);run(new,'ir',str(src),ok=False);negative+=1
        cases=[
            'trait A{}trait B{}impl A for int{} T keep<T:A+B>(T a){return a;}int main(){return keep::<int>(42);}',
            'trait A{}impl A for int{}impl A for uint64{} T keep<T:A>(T a){return a;}int main(){return keep::<int>(42);}',
            'trait A{}impl A for int{} T keep<T>(T a){return a;}int main(){return keep::<int>(42);}',
            'trait A{}impl A for int{} T keep<T:A>(T a){return a;}int main(){return keep(42);}',
            'trait A{}trait B:A{}impl A for int{}impl B for int{} T keep<T:B>(T a){return a;}int main(){return keep::<int>(42);}',
            'trait Ready{pure static int m(Self x);}impl Ready for int{pure static int m(int x){return x;}} T keep<T:Ready>(T a){return a;}int main(){return keep::<int>(42);}']
        for s in cases:src.write_text(s);run(new,'ir',str(src),ok=False);negative+=1
    print(f'{direct} direct source/IR VM outcomes; {native} native C11/Rust outcomes; {compat} exact prior wire comparisons; {oldrefused} prior marker refusals; {negative} unsupported/wrong marker refusals')
if __name__=='__main__':main(*sys.argv[1:])
