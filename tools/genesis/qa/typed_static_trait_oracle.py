"""Finite explicit pure scalar static dispatch qualification against independent outcomes."""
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
    trait='trait Score{pure static int calc(Self x,int y,bool flag);}'
    impls='impl Score for int{static int calc(int x,int y,bool flag){if(flag){return x+y;}else{return x-y;}}}impl Score for bool{static int calc(bool x,int y,bool flag){if(x==flag){return y;}else{return -y;}}}'
    header=trait+impls
    def structure(data):
        return [(" ".join(line.split()[:2]+line.split()[4:]) if line.startswith("fn ") else line) for line in data.decode().splitlines()]
    plain='pure int __genesis_trait_Score_i64_calc(int x,int y,bool flag){if(flag){return x+y;}else{return x-y;}}pure int __genesis_trait_Score_bool_calc(bool x,int y,bool flag){if(x==flag){return y;}else{return -y;}}'
    body='int main(){return Score::int::calc(Score::bool::calc(true,20,true),22,true);}'
    mono_body='int main(){return __genesis_trait_Score_i64_calc(__genesis_trait_Score_bool_calc(true,20,true),22,true);}'
    counts={'vm':0,'trap':0,'native':0,'prior_wire':0,'prior_refusal':0,'negative':0}
    with tempfile.TemporaryDirectory() as td:
        root=Path(td);src=root/'sample.dur';ir=root/'sample.durir';mono=root/'mono.dur'
        old_sources=[
            'int main(){return 42;}',
            'T keep<T>(T a){return a;}int main(){return keep::<int>(42);}',
            'A keep<A,B>(A a,B b){return a;}int main(){if(keep::<bool,int>(true,0)){return keep::<int,bool>(42,false);}else{return 0;}}',
            'trait A{}impl A for int{} T keep<T:A>(T a){return a;}int main(){return keep::<int>(42);}',
            'int main(){mut int x=20;x=x+22;return x;}']
        for s in old_sources:
            src.write_text(s);assert run(new,'ir',str(src))==run(old,'ir',str(src));counts['prior_wire']+=1
        src.write_text(header+body);mono.write_text(plain+mono_body)
        wire=run(new,'ir',str(src));assert wire==run(new,'ir',str(src));ir.write_bytes(wire)
        assert structure(wire)==structure(run(new,'ir',str(mono)))
        run(old,'ir',str(src),ok=False);counts['prior_refusal']+=1
        for tag,values in [('i64',(MIN,-1,0,1,MAX)),('bool',(False,True))]:
            for x,y,flag in itertools.product(values,(MIN,-1,0,1,MAX),(False,True)):
                expected=x+y if tag=='i64' and flag else x-y if tag=='i64' else y if x==flag else -y
                for p in (src,ir,mono):
                    result=val(new,p,f'__genesis_trait_Score_{tag}_calc',(x,y,flag))
                    if MIN<=expected<=MAX:
                        assert result['outcome']=='returned' and result['value']=={'int':str(expected)},(x,y,flag,result)
                        counts['vm']+=1
                    else:
                        assert result['outcome']=='trapped' and 'overflow' in str(result).lower(),(x,y,flag,result)
                        counts['trap']+=1
        for x,y,flag in itertools.product((False,True),(-5,0,42),(False,True)):
            expr=f'Score::bool::calc({str(x).lower()},{y},{str(flag).lower()})'
            src.write_text(header+'int main(){int n=Score::int::calc(0,0,true);return n+'+expr+';}')
            expected=y if x==flag else -y
            for lang,cmd,suffix in [('c',['cc','-std=c11','-O2'],'c'),('rust',['rustc','--edition=2021','-O'],'rs')]:
                f=root/f'out.{suffix}';f.write_bytes(run(new,'convert',str(src),'--to',lang));exe=root/f'exe_{suffix}'
                subprocess.run(cmd+[str(f),'-o',str(exe)],check=True,capture_output=True,timeout=30)
                assert subprocess.check_output([exe],timeout=5).decode().strip()==str(expected);counts['native']+=1
        negatives=[
            'int main(){return Score::auto::calc(1,2,true);}',
            'int main(){return Score::int::calc(false,2,true);}',
            'int main(){return Score::int::calc(1,false,true);}',
            'int main(){return Score::int::calc(1,2);}',
            'int main(){return Score::int::calc(1,2,true);}', # unused Bool impl
            'int main(){return Score::bool::calc(true,2,true);}', # unused Int impl
            'int __genesis_trait_Score_i64_calc(int x){return 0;}'+body]
        for s in negatives:
            src.write_text(header+s);run(new,'ir',str(src),ok=False);counts['negative']+=1
    print(counts)
if __name__=='__main__':main(*sys.argv[1:])
