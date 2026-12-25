#!/usr/bin/env python3
import itertools,json,subprocess,sys,tempfile
from pathlib import Path
MIN,MAX=-(1<<63),(1<<63)-1

def run(exe,*args,ok=True):
    p=subprocess.run([exe,'typed',*map(str,args)],capture_output=True,timeout=30)
    if ok: assert p.returncode==0,(args,p.stderr);return p.stdout
    assert p.returncode!=0 and not p.stdout,(args,p.stdout,p.stderr);return p.stderr.decode()

def main(new,old):
    counts=dict(vm=0,compile_traps=0,literal_only=0,native=0,prior_wire=0,prior_refusal=0,negative=0,max_bindings=0)
    with tempfile.TemporaryDirectory() as d:
        d=Path(d);src=d/'p.dur';ir=d/'p.durir';rec=d/'recovered.dur'
        for s in ['int main(){return 42;}', 'int main(){const int x=20+22;return x;}', 'int main(){const bool x=false&&1/0==0;if(x){return 0;}else{return 42;}}','pure int add(int a,int b){return a+b;}int main(){return add(20,22);}','int comptime(){return 42;}int main(){return comptime();}']:
            src.write_text(s);assert run(new,'ir',src)==run(old,'ir',src);counts['prior_wire']+=1
        header='pure int add(int a,int b){return a+b;}pure bool pos(int x){return x>0;}pure bool bad(){return 1/0==0;}'
        for a,b in itertools.product((MIN,-2,-1,0,1,42,MAX),repeat=2):
            src.write_text(header+f'int main(){{comptime int x=add({a},{b});comptime bool y=pos(x);comptime bool z=false&&bad();if(z){{return 0;}}else{{if(y){{return x;}}else{{return x;}}}}}}')
            value=a+b
            if not MIN<=value<=MAX:
                assert 'Overflow' in run(new,'ir',src,ok=False);counts['compile_traps']+=1;continue
            wire=run(new,'ir',src);ir.write_bytes(wire);assert 'dur_genesis_comptime' not in wire.decode()
            main_wire=wire.decode().split('fn main ',1)[1].split('\nend\n',1)[0].splitlines()[1:]
            assert not any(x.startswith('call ') or x=='add' for x in main_wire)
            if value<0 and value!=MIN: assert any(main_wire[i:i+2]==[f'const {-value}','neg'] for i in range(len(main_wire)))
            else: assert f'const {value}' in main_wire
            assert f'bool {str(value>0).lower()}' in main_wire;counts['literal_only']+=1
            rec.write_bytes(run(new,'recover',ir))
            for file in (src,ir,rec):
                result=json.loads(run(new,'run',file,'--trace',128));assert result['outcome']=='returned' and int(result['value']['int'])==value;assert all(e['function']=='main' for e in result['trace']);counts['vm']+=1
            run(old,'ir',src,ok=False);counts['prior_refusal']+=1
        for x in (-7,0,42):
            src.write_text(header+f'int main(){{comptime int a=add({x},0);comptime int b=add(a,0);return b;}}')
            for lang,cmd,suffix in [('c',['cc','-std=c11','-O2'],'c'),('rust',['rustc','--edition=2021','-O'],'rs')]:
                out=d/f'out.{suffix}';out.write_bytes(run(new,'convert',src,'--to',lang));exe=d/f'exe_{suffix}';subprocess.run(cmd+[str(out),'-o',str(exe)],check=True,capture_output=True,timeout=30);assert subprocess.check_output([exe],timeout=5).decode().strip()==str(x);counts['native']+=1
        for s,token in [('pure int div(int x){return 1/x;}int main(){comptime int a=div(0);return 42;}','DivisionByZero'),('pure int shift(int x){return 1<<x;}int main(){comptime int a=shift(64);return 42;}','InvalidShift'),('pure int bad(){return 9223372036854775807+1;}int hidden(){comptime int a=bad();return 0;}int main(){return 42;}','Overflow'),('pure bool bad(){return 1/0==0;}int main(){comptime bool a=true&&bad();return 42;}','DivisionByZero'),('int f(int x){comptime int y=x;return y;}int main(){return f(42);}','runtime or forward'),('int main(){int a=1;comptime int x=a;return x;}','runtime or forward'),('int main(){comptime int x=y;comptime int y=42;return x;}','runtime or forward'),('int a(){return 42;}int main(){comptime int x=a();return x;}','explicit ordinary pure'),('int main(){if(true){comptime int x=42;return x;}else{return 0;}}','root declarations')]:
            src.write_text(s);assert token in run(new,'ir',src,ok=False);counts['negative']+=1
        for s in ['pure int f(int x){return x;}int main(){comptime bool x=f(42);return 0;}', 'pure int f(int x){return x;}int main(){comptime int x=f(true);return x;}', 'pure int f(int x){return x;}int main(){comptime int x=f();return x;}', 'pure int f(){return f();}int main(){comptime int x=f();return x;}', 'int main(){comptime int x=1;comptime int x=2;return x;}', 'pure int dur_genesis_comptime_1_0(){return 0;}int main(){comptime int x=42;return x;}']:
            src.write_text(s);run(new,'ir',src,ok=False);counts['negative']+=1
        heavy='pure int f0(){return 1;}'+''.join(f'pure int f{i}(){{return f{i-1}()+f{i-1}();}}' for i in range(1,12))+'int main(){comptime int x=f11();return x;}'
        src.write_text(heavy);assert 'FuelExhausted' in run(new,'ir',src,ok=False);counts['negative']+=1
        prefix='pure int add(int a,int b){return a+b;}int main(){comptime int a0=add(0,0);';body=''.join(f'comptime int a{i}=add(a{i-1},1);' for i in range(1,8));src.write_text(prefix+body+'return a7;}');r=json.loads(run(new,'run',src));assert int(r['value']['int'])==7;counts['max_bindings']+=1
        src.write_text(prefix+body+'comptime int a8=add(a7,1);return a8;}');assert 'limit' in run(new,'ir',src,ok=False);counts['negative']+=1
    print(counts)
if __name__=='__main__':main(*sys.argv[1:])
