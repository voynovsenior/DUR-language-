#!/usr/bin/env python3
import itertools,json,subprocess,sys,tempfile
from pathlib import Path
MIN,MAX=-(1<<63),(1<<63)-1

def run(exe,*args,ok=True):
    p=subprocess.run([exe,'typed',*map(str,args)],capture_output=True,timeout=30)
    if ok: assert p.returncode==0,(args,p.stderr);return p.stdout
    assert p.returncode!=0 and not p.stdout,(args,p.stdout,p.stderr)

def shape(wire):
    return [' '.join(l.split()[:2]+l.split()[4:]) if l.startswith('fn ') else l for l in wire.decode().splitlines()]

def main(new,old):
    counts=dict(vm=0,trap=0,scrutinee_once=0,wire_recovery=0,native=0,prior_wire=0,prior_refusal=0,negative=0,max_arms=0)
    with tempfile.TemporaryDirectory() as d:
        d=Path(d);src=d/'p.dur';ir=d/'p.durir';rec=d/'recovered.dur'
        for s in ['int main(){return 42;}', 'int main(){match(true){true=>{return 42;},false=>{return 0;}}}', 'int main(){match(false){true=>{return 0;},_=>{return 42;}}}', 'int main(){match(true){false=>{return 0;},_=>{return 42;}}}', 'T id<T>(T a){return a;}int main(){return id::<int>(42);}', 'int main(){mut int x=20;x=x+22;return x;}']:
            src.write_text(s);assert run(new,'ir',src)==run(old,'ir',src);counts['prior_wire']+=1
        def module(order,mainarg):
            labels={MIN:'return 42;',-1:'return 41;',0:'return 1/0;',MAX:'return 9223372036854775807+1;'}
            return 'int scrape(int x){return x;}int select(int x){match(scrape(x)){'+''.join(f'{v}=>{{{labels[v]}}},' for v in order)+'_=>{return 7;}}}int main(){return select('+str(mainarg)+');}'
        for order in itertools.permutations([MIN,-1,0,MAX]):
            src.write_text(module(order,42));wire=run(new,'ir',src);ir.write_bytes(wire);rec.write_bytes(run(new,'recover',ir));assert shape(wire)==shape(run(new,'ir',rec));counts['wire_recovery']+=1
            run(old,'ir',src,ok=False);counts['prior_refusal']+=1
            assert wire==run(new,'ir',src)
            for x in [MIN,-2,-1,0,1,42,MAX]:
                for file in (src,ir,rec):
                    result=json.loads(run(new,'run',file,'--function','select','--arg',x,'--trace',128,'--fuel',128))
                    assert sum(e['function']=='scrape' and e['pc']==0 and e['phase']=='before' for e in result['trace'])==1
                    counts['scrutinee_once']+=1
                    if x==0 or x==MAX: assert result['outcome']=='trapped' and result['trap']['kind']==('division_by_zero' if x==0 else 'overflow');counts['trap']+=1
                    else: assert result['outcome']=='returned' and int(result['value']['int'])=={MIN:42,-1:41}.get(x,7);counts['vm']+=1
        order=[MIN,-1,0,MAX]
        for x in [MIN,-2,-1,1,42]:
            src.write_text(module(order,x))
            for lang,cmd,suffix in [('c',['cc','-std=c11','-O2'],'c'),('rust',['rustc','--edition=2021','-O'],'rs')]:
                out=d/f'out.{suffix}'; out.write_bytes(run(new,'convert',src,'--to',lang));exe=d/f'exe_{suffix}'
                subprocess.run(cmd+[str(out),'-o',str(exe)],check=True,capture_output=True,timeout=40)
                assert subprocess.check_output([exe],timeout=5).decode().strip()==str({MIN:42,-1:41}.get(x,7));counts['native']+=1
        src.write_text('int f(int x){match(x){'+''.join(f'{i}=>{{return {i+10};}},' for i in range(8))+'_=>{return 99;}}}int main(){return 0;}')
        for i in range(-1,9):
            r=json.loads(run(new,'run',src,'--function','f','--arg',i));assert int(r['value']['int'])==(i+10 if 0<=i<8 else 99);counts['max_arms']+=1
        # First scrutinee trap must win, before any pattern return or branch trap.
        src.write_text('int f(int x){match(x+1){0=>{return 1/0;},_=>{return 42;}}}int main(){return 0;}')
        r=json.loads(run(new,'run',src,'--function','f','--arg',MAX,'--trace',64));assert r['trap']['kind']=='overflow';assert not any(e['op'].startswith('BranchFalse') for e in r['trace']);counts['trap']+=1
        invalid=['int main(){match(1){1=>{return 1;}}}','int main(){match(1){1=>{return 1;},1=>{return 2;},_=>{return 0;}}}','int main(){match(1){1=>{return 1;},0x1=>{return 2;},_=>{return 0;}}}','int main(){match(1){0=>{return 1;},-0=>{return 2;},_=>{return 0;}}}','int main(){match(1){1=>{return 1;},_=>{return 2;},_=>{return 3;}}}','int main(){match(1){1=>{return 1;},_=>{return 2;},2=>{return 3;}}}','int main(){match(true){1=>{return 1;},_=>{return 0;}}}','int main(){match(1){1=>{return true;},_=>{return 0;}}}','int main(){match(1){1=>{int a=1;return a;},_=>{return 0;}}}','int main(){if(true){match(1){1=>{return 1;},_=>{return 0;}}}else{return 2;}}','int main(){match(1){1=>{return 1;},_=>{return 0;}}return 2;}','int main(){match(1){1=>{return 1;},_=>{if(true){return 0;}else{return 2;}}}}','int main(){match(1){9223372036854775808=>{return 1;},_=>{return 0;}}}','int main(){match(1){-9223372036854775809=>{return 1;},_=>{return 0;}}}','int main(){match(1){'+''.join(f'{i}=>{{return {i};}},' for i in range(9))+'_=>{return 99;}}}', ''.join(f'int f{i}(int x){{match(x){{1=>{{return 1;}},_=>{{return 0;}}}}}}' for i in range(9))+'int main(){return 0;}', 'T f<T>(T x){match(x){1=>{return 1;},_=>{return 0;}}}int main(){return f::<int>(1);}']
        for s in invalid:src.write_text(s);run(new,'ir',src,ok=False);counts['negative']+=1
    print(counts)
if __name__=='__main__':main(*sys.argv[1:])
