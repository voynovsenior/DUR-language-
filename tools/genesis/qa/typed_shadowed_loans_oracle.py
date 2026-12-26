#!/usr/bin/env python3
"""Independent bigint and Boolean VM/native checks of lexical loan shadow identities."""
import argparse,ctypes,hashlib,itertools,json,random,subprocess,tempfile
from pathlib import Path
H=lambda b:hashlib.sha256(b).hexdigest()
M=2**63-1;L=-2**63
SOURCE="""int shadow(int n,int y){int x=n;ref int q=ref x;mut int out=0;{mut int x=y;mut ref int p=mut ref x;*p=*p+*q;out=*p;}return out+x;}
int alias(int n,int y){mut int x=n;mut ref int p=mut ref x;{mut int x=y;mut ref int p=mut ref x;*p=*p+1;}*p=*p+2;return x;}
int initializer(int n){int x=n;{int x=x+1;ref int p=ref x;return *p;}}
int branch(int n,int y,bool b){mut int x=n;if(b){mut int x=y;mut ref int p=mut ref x;*p=*p+1;}else{mut ref int p=mut ref x;*p=*p+1;}return x;}
bool flag(bool x,bool y){mut bool q=x;mut ref bool p=mut ref q;{mut bool q=y;mut ref bool p=mut ref q;*p=!*p;}*p=!*p;return q;}
int main(){return shadow(20,2);}"""
def checked(*values):
    return values[-1] if all(L<=v<=M for v in values) else None
if __name__=='__main__':
    assert __debug__
    p=argparse.ArgumentParser()
    for arg in ('candidate','reference','llc'):p.add_argument('--'+arg,type=Path,required=True)
    a=p.parse_args();new,old,llc=[x.resolve(strict=True) for x in (a.candidate,a.reference,a.llc)];counts={}
    def add(k):counts[k]=counts.get(k,0)+1
    def run(c,*args,ok=True):
        p=subprocess.run([c,'typed',*map(str,args)],capture_output=True,timeout=15)
        assert (p.returncode==0)==ok,(args,p.stderr,p.stdout);return p.stdout if ok else p.stderr
    def expected(fn,x,y,b):
        if fn=='shadow':return checked(x+y,x+y+x)
        if fn=='alias':return checked(y+1,x+2)
        if fn=='initializer':return checked(x+1)
        if fn=='branch':return checked(y+1,x) if b else checked(x+1)
        raise AssertionError(fn)
    with tempfile.TemporaryDirectory(prefix='dur-shadow-loan-') as td:
        root=Path(td);src=root/'sample.dur';ir=root/'sample.durir';rec=root/'recover.dur'
        for s in ['int main(){return 42;}','int main(){mut int x=20;mut ref int p=mut ref x;*p=*p+22;return x;}',
                  'int main(){int x=21;ref int p=ref x;ref int q=ref p;return *p+*q;}',
                  'int main(){mut int x=20;{mut ref int p=mut ref x;*p=*p+22;}return x;}',
                  'int main(){mut int x=20;if(true){mut ref int p=mut ref x;*p=*p+22;return *p;}else{ref int p=ref x;return 1/(*p-20);}}',
                  'int f(bool b){mut int x=20;if(b){mut ref int p=mut ref x;*p=42;}else{x=0;}return x;}int main(){return f(true);}',
                  'int main(){int x=20;{int x=42;return x;}}']:
            src.write_text(s);assert run(new,'ir',src)==run(old,'ir',src);add('prior_wire')
        for s in SOURCE.splitlines()[:-1]:
            src.write_text(s+'int main(){return 0;}');run(old,'ir',src,ok=False);add('prior_refusal')
        src.write_text(SOURCE);wire=run(new,'ir',src);assert wire==run(new,'ir',src);ir.write_bytes(wire);rec.write_bytes(run(new,'recover',ir))
        ll=root/'sample.ll';ll.write_bytes(run(new,'llvm',src,'--target','x86_64-linux'));obj=root/'sample.o';so=root/'sample.so'
        subprocess.run([llc,'-filetype=obj','-relocation-model=pic',ll,'-o',obj],check=True,capture_output=True,timeout=30)
        subprocess.run(['cc','-shared',obj,'-o',so],check=True,capture_output=True,timeout=30)
        lib=ctypes.CDLL(str(so));I=ctypes.c_int64;B=ctypes.c_uint8
        edges=[L,L+1,-1,0,1,20,M-1,M];rng=random.Random(90)
        values=list(itertools.product(edges,edges))+[(rng.randint(L,M),rng.randint(L,M)) for _ in range(90)]
        for fn,types in [('shadow',[I,I]),('alias',[I,I]),('initializer',[I]),('branch',[I,I,B])]:
            native=getattr(lib,'dur8_'+fn);native.argtypes=[*types,ctypes.POINTER(I)];native.restype=ctypes.c_int32
            rows=[(x,0,False) for x in edges] if fn=='initializer' else [(x,y,b) for x,y in values for b in ((False,True) if fn=='branch' else (False,))]
            for x,y,b in rows:
                want=expected(fn,x,y,b);args=[x] if fn=='initializer' else ([x,y,str(b).lower()] if fn=='branch' else [x,y])
                for path in (src,ir,rec):
                    command=['run',path,'--function',fn]
                    for arg in args:command+=['--arg',arg]
                    result=json.loads(run(new,*command))
                    if want is not None:assert result['outcome']=='returned' and result['value']=={'int':str(want)},(fn,x,y,b,result,want);add('vm')
                    else:assert result['outcome']=='trapped' and 'overflow' in str(result).lower(),(fn,x,y,b,result);add('vm_trap')
                out=I(-123);nargs=[x] if fn=='initializer' else ([x,y,int(b)] if fn=='branch' else [x,y]);status=native(*nargs,ctypes.byref(out))
                if want is not None:assert status==0 and out.value==want,(fn,x,y,b,status,out.value,want);add('native')
                else:assert status==1 and out.value==-123,(fn,x,y,b,status,out.value);add('native_trap_no_store')
        flag=lib.dur8_flag;flag.argtypes=[B,B,ctypes.POINTER(B)];flag.restype=ctypes.c_int32
        for x,y in itertools.product((False,True),repeat=2):
            for path in (src,ir,rec):
                result=json.loads(run(new,'run',path,'--function','flag','--arg',str(x).lower(),'--arg',str(y).lower()))
                assert result['value']=={'bool':not x},result;add('vm_bool')
            out=B(99);assert flag(int(x),int(y),ctypes.byref(out))==0 and out.value==int(not x);add('native_bool')
        for s in [
            "int main(){mut int x=20;{mut int x=42;mut ref int p=mut ref x;x=0;return *p;}}",
            "int main(){int x=20;{int x=42;ref int p=ref x;}return *p;}",
            "int main(){int x=20;{int x=21;int x=42;ref int p=ref x;return *p;}}",
            "int main(){int x=20;{mut int x=42;mut ref int p=mut ref x;mut ref int q=mut ref p;return *q;}}",
        ]:
            src.write_text(s);err=run(new,'ir',src,ok=False)
            if 'x=0;return *p' in s:assert b'DUR-O002' in err,err
            add('negative')
    print(json.dumps({'profile':'genesis-typed-shadowed-loans','compiler_sha256':H(new.read_bytes()),'reference_sha256':H(old.read_bytes()),'llc_sha256':H(llc.read_bytes()),'cases':sum(counts.values()),'counts':counts,'passed':True},indent=2,sort_keys=True))
