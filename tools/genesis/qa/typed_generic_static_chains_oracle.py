#!/usr/bin/env python3
"""Independent generic receiver chain outcomes on VM and real LLVM x64."""
import argparse,ctypes,hashlib,itertools,json,random,subprocess,tempfile
from pathlib import Path
H=lambda b:hashlib.sha256(b).hexdigest()
M=2**63-1;L=-2**63
SOURCE="trait Step{pure static Self bump(Self x);}trait Eval{pure static int calc(Self x,int y);}impl Step for int{static int bump(int x){return x+1;}}impl Step for bool{static bool bump(bool x){return !x;}}impl Eval for int{static int calc(int x,int y){return x+y;}}impl Eval for bool{static int calc(bool x,int y){if(x){return y+1;}else{return y-1;}}}int fold<T:Step+Eval>(T a,int y){T alias=Step::auto::bump(a);return Eval::auto::calc(Step::auto::bump(alias),y);}int main(){return fold::<int>(20,19)+fold::<bool>(true,0);}"
if __name__=='__main__':
    assert __debug__
    p=argparse.ArgumentParser()
    for arg in ('candidate','reference','llc'):p.add_argument('--'+arg,type=Path,required=True)
    a=p.parse_args();new,old,llc=[x.resolve(strict=True) for x in (a.candidate,a.reference,a.llc)];counts={}
    def add(k):counts[k]=counts.get(k,0)+1
    def run(c,*args,ok=True):
        p=subprocess.run([c,'typed',*map(str,args)],capture_output=True,timeout=15)
        assert (p.returncode==0)==ok,(args,p.stderr,p.stdout);return p.stdout
    def expected(t,x,y):
        if t=='bool':
            z=y+(1 if x else -1);return z if L<=z<=M else None
        a=x+1;b=a+1;z=b+y
        return z if all(L<=v<=M for v in (a,b,z)) else None
    with tempfile.TemporaryDirectory(prefix='dur-static-chains-') as td:
        root=Path(td);src=root/'sample.dur';ir=root/'sample.durir'
        for s in ['int main(){return 42;}','T id<T>(T a){return a;}int main(){return id::<int>(42);}',
                  'trait A{}trait B{}impl A for int{}impl B for int{} T id<T:A+B>(T a){return a;}int main(){return id::<int>(42);}',
                  'trait A{pure static int f(Self x);}trait B{pure static int f(Self x);}impl A for int{static int f(int x){return x;}}impl B for int{static int f(int x){return A::int::f(x);}}int main(){return B::int::f(42);}',
                  'trait A{pure static Self f(Self x){return x;}}impl A for int{}int main(){return A::int::f(42);}',
                  'trait A{pure static int f(Self x);}impl A for int{static int f(int x){return x;}}int f<T:A>(T a){return A::auto::f(a);}int main(){return f::<int>(42);}']:
            src.write_text(s);assert run(new,'ir',src)==run(old,'ir',src);add('prior_wire')
        src.write_text(SOURCE);run(old,'ir',src,ok=False);add('prior_refusal')
        wire=run(new,'ir',src);assert wire==run(new,'ir',src);ir.write_bytes(wire)
        ll=root/'sample.ll';ll.write_bytes(run(new,'llvm',src,'--target','x86_64-linux'));obj=root/'sample.o';so=root/'sample.so'
        subprocess.run([llc,'-filetype=obj','-relocation-model=pic',ll,'-o',obj],check=True,capture_output=True,timeout=30)
        subprocess.run(['cc','-shared',obj,'-o',so],check=True,capture_output=True,timeout=30)
        lib=ctypes.CDLL(str(so));rng=random.Random(88)
        edges=[L,L+1,L+2,-1,0,1,M//2,M-2,M-1,M]
        pairs=list(itertools.product(edges,edges))+[(rng.randint(L,M),rng.randint(L,M)) for _ in range(100)]
        for t,values in [('i64',pairs),('bool',list(itertools.product((False,True),edges+[rng.randint(L,M) for _ in range(100)])))]:
            fn='fold__genesis_'+t;native=getattr(lib,'dur8_'+fn);native.argtypes=[ctypes.c_uint8 if t=='bool' else ctypes.c_int64,ctypes.c_int64,ctypes.POINTER(ctypes.c_int64)];native.restype=ctypes.c_int32
            for x,y in values:
                want=expected(t,x,y)
                for pth in (src,ir):
                    result=json.loads(run(new,'run',pth,'--function',fn,'--arg',str(x).lower(),'--arg',y))
                    if want is not None:assert result['outcome']=='returned' and result['value']=={'int':str(want)},result;add('vm')
                    else:assert result['outcome']=='trapped' and 'overflow' in str(result).lower(),result;add('vm_trap')
                out=ctypes.c_int64(-123);status=native(x,y,ctypes.byref(out))
                if want is not None:assert status==0 and out.value==want;add('native')
                else:assert status==1 and out.value==-123;add('native_trap_no_store')
        for s in [
            "trait A{pure static int f(Self x);}impl A for int{static int f(int x){return x;}}int f<T:A>(T a){return A::auto::f(A::auto::f(a));}int main(){return f::<int>(42);}",
            "trait A{pure static int f(Self x);}impl A for int{static int f(int x){return x;}}int f<T:A>(T a){int b=42;return A::auto::f(b);}int main(){return f::<int>(42);}",
            "trait A{pure static Self f(Self x);}impl A for int{static int f(int x){return x;}}T f<T:A>(T a){mut T b=a;return A::auto::f(b);}int main(){return f::<int>(42);}",
        ]:
            src.write_text(s);run(new,'ir',src,ok=False);add('negative')
    print(json.dumps({'profile':'genesis-typed-generic-static-receiver-chains','compiler_sha256':H(new.read_bytes()),'reference_sha256':H(old.read_bytes()),'llc_sha256':H(llc.read_bytes()),'cases':sum(counts.values()),'counts':counts,'passed':True},indent=2,sort_keys=True))
