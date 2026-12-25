"""Finite two-method explicit static trait dispatch, cross-method calls and trap ordering."""
import itertools,json,subprocess,sys,tempfile
from pathlib import Path
MIN,MAX=-(1<<63),(1<<63)-1
def main(new,old):
    new,old=map(lambda p:Path(p).resolve(),(new,old))
    def run(c,*args,ok=True):
        p=subprocess.run([c,'typed',*args],capture_output=True,timeout=15)
        assert (p.returncode==0)==ok,(args,p.stderr,p.stdout)
        return p.stdout
    def val(c,p,name,args):
        flags=['run',str(p),'--function',name]
        for x in args:flags+=['--arg',str(x).lower()]
        return json.loads(run(c,*flags))
    trait='trait Duo{pure static Self pick(Self a,Self b,bool flag);pure static int score(Self a,int n);}'
    impls='impl Duo for int{static int score(int a,int n){return Duo::int::pick(a,n,true)+n;}static int pick(int a,int b,bool flag){if(flag){return a;}else{return b;}}}impl Duo for bool{static bool pick(bool a,bool b,bool flag){if(flag){return a;}else{return b;}}static int score(bool a,int n){if(Duo::bool::pick(a,false,true)){return n+1;}else{return n-1;}}}'
    header=trait+impls
    def structure(data):
        return [(" ".join(line.split()[:2]+line.split()[4:]) if line.startswith("fn ") else line) for line in data.decode().splitlines()]
    plain='pure int __genesis_trait_Duo_i64_score(int a,int n){return __genesis_trait_Duo_i64_pick(a,n,true)+n;}pure int __genesis_trait_Duo_i64_pick(int a,int b,bool flag){if(flag){return a;}else{return b;}}pure bool __genesis_trait_Duo_bool_pick(bool a,bool b,bool flag){if(flag){return a;}else{return b;}}pure int __genesis_trait_Duo_bool_score(bool a,int n){if(__genesis_trait_Duo_bool_pick(a,false,true)){return n+1;}else{return n-1;}}'
    body='int main(){return Duo::int::score(20,Duo::bool::score(true,21));}'
    mono_body='int main(){return __genesis_trait_Duo_i64_score(20,__genesis_trait_Duo_bool_score(true,21));}'
    counts={'vm':0,'trap':0,'native':0,'prior_wire':0,'prior_refusal':0,'negative':0}
    with tempfile.TemporaryDirectory() as td:
        root=Path(td);src=root/'sample.dur';ir=root/'sample.durir';mono=root/'mono.dur'
        old_sources=[
            'int main(){return 42;}',
            'trait Read{pure static int calc(Self x);}impl Read for int{static int calc(int x){return x;}}int main(){return Read::int::calc(42);}',
            'trait Read{pure static Self calc(Self x);}impl Read for bool{static bool calc(bool x){return !x;}}impl Read for int{static int calc(int x){return x+1;}}int main(){if(Read::bool::calc(false)){return Read::int::calc(41);}else{return 0;}}',
            'trait A{}impl A for int{} T keep<T:A>(T a){return a;}int main(){return keep::<int>(42);}',
            'A first<A,B>(A a,B b){return a;}int main(){return first::<int,bool>(42,true);}']
        for s in old_sources:
            src.write_text(s);assert run(new,'ir',str(src))==run(old,'ir',str(src));counts['prior_wire']+=1
        src.write_text(header+body);mono.write_text(plain+mono_body)
        wire=run(new,'ir',str(src));assert wire==run(new,'ir',str(src));ir.write_bytes(wire)
        assert structure(wire)==structure(run(new,'ir',str(mono)))
        run(old,'ir',str(src),ok=False);counts['prior_refusal']+=1
        for tag,values in [('i64',(MIN,-1,0,1,MAX)),('bool',(False,True))]:
            for x,y,flag in itertools.product(values,values,(False,True)):
                expected=x if flag else y
                for p in (src,ir,mono):
                    result=val(new,p,f'__genesis_trait_Duo_{tag}_pick',(x,y,flag))
                    target={'bool':expected} if tag=='bool' else {'int':str(expected)}
                    assert result['outcome']=='returned' and result['value']==target;counts['vm']+=1
            for x,y in itertools.product(values,(MIN,-1,0,1,MAX)):
                expected=x+y if tag=='i64' else y+1 if x else y-1
                for p in (src,ir,mono):
                    result=val(new,p,f'__genesis_trait_Duo_{tag}_score',(x,y))
                    if MIN<=expected<=MAX:
                        assert result['outcome']=='returned' and result['value']=={'int':str(expected)}
                        counts['vm']+=1
                    else:
                        assert result['outcome']=='trapped' and 'overflow' in str(result).lower()
                        counts['trap']+=1
        for x,n,m in itertools.product((False,True),(-5,0,42),(1,3)):
            src.write_text(header+f'int main(){{return Duo::int::score({m},Duo::bool::score({str(x).lower()},{n}));}}')
            expected=m+n+(1 if x else -1)
            for lang,cmd,suffix in [('c',['cc','-std=c11','-O2'],'c'),('rust',['rustc','--edition=2021','-O'],'rs')]:
                f=root/f'out.{suffix}';f.write_bytes(run(new,'convert',str(src),'--to',lang));exe=root/f'exe_{suffix}'
                subprocess.run(cmd+[str(f),'-o',str(exe)],check=True,capture_output=True,timeout=30)
                assert subprocess.check_output([exe],timeout=5).decode().strip()==str(expected);counts['native']+=1
        negatives=[
            'int main(){return Duo::auto::score(1,2);}',
            'int main(){return Duo::int::pick(false,1,true);}',
            'int main(){return Duo::int::score(1,false);}',
            'int main(){return Duo::int::score(1);}',
            'int main(){return Duo::int::score(1,2);}', # unused Bool methods
            'int __genesis_trait_Duo_i64_score(int x){return 0;}'+body]
        for s in negatives:
            src.write_text(header+s);run(new,'ir',str(src),ok=False);counts['negative']+=1
    print(counts)
if __name__=='__main__':main(*sys.argv[1:])
