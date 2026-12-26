#!/usr/bin/env python3
"""Independent concrete generic-static checked arithmetic outcomes in VM and LLVM x64."""
import argparse,ctypes,hashlib,itertools,json,random,subprocess,tempfile
from pathlib import Path
H=lambda b:hashlib.sha256(b).hexdigest()
M=2**63-1;L=-2**63
SOURCE="trait A{pure static int calc(Self x,int y);}trait B{pure static int calc(Self x,int y);}impl A for int{static int calc(int x,int y){return x+y;}}impl A for bool{static int calc(bool x,int y){if(x){return y+1;}else{return y;}}}impl B for int{static int calc(int x,int y){return x-y;}}impl B for bool{static int calc(bool x,int y){if(x){return y;}else{return y-1;}}}int both<T:A+B>(T a,int y){return A::auto::calc(a,y)+B::auto::calc(a,y);}int main(){return both::<int>(20,3)+both::<bool>(true,0)+1;}"
if __name__=='__main__':
    assert __debug__
    p=argparse.ArgumentParser()
    for arg in ('candidate','reference','llc'):p.add_argument('--'+arg,type=Path,required=True)
    a=p.parse_args();new,old,llc=[x.resolve(strict=True) for x in (a.candidate,a.reference,a.llc)];counts={}
    def add(k):counts[k]=counts.get(k,0)+1
    def run(c,*args,ok=True):
        p=subprocess.run([c,'typed',*map(str,args)],capture_output=True,timeout=15)
        assert (p.returncode==0)==ok,(args,p.stderr,p.stdout);return p.stdout
    def compare(t,x,y):
        if t=='bool':left=y+int(x);right=y-int(not x)
        else:left=x+y;right=x-y
        result=left+right
        return result if all(L<=v<=M for v in (left,right,result)) else None
    with tempfile.TemporaryDirectory(prefix='dur-generic-static-') as td:
        root=Path(td);src=root/'sample.dur';ir=root/'sample.durir'
        for s in ['int main(){return 42;}','T id<T>(T a){return a;}int main(){return id::<int>(42);}',
                  'trait A{}trait B{}impl A for int{}impl B for int{} T id<T:A+B>(T a){return a;}int main(){return id::<int>(42);}',
                  'trait A{pure static int f(Self x);}trait B{pure static int f(Self x);}impl A for int{static int f(int x){return x;}}impl B for int{static int f(int x){return A::int::f(x);}}int main(){return B::int::f(42);}',
                  'trait A{pure static Self f(Self x){return x;}}impl A for int{}int main(){return A::int::f(42);}']:
            src.write_text(s);assert run(new,'ir',src)==run(old,'ir',src);add('prior_wire')
        src.write_text(SOURCE);run(old,'ir',src,ok=False);add('prior_refusal')
        wire=run(new,'ir',src);assert wire==run(new,'ir',src);ir.write_bytes(wire)
        ll=root/'sample.ll';ll.write_bytes(run(new,'llvm',src,'--target','x86_64-linux'));obj=root/'sample.o';so=root/'sample.so'
        subprocess.run([llc,'-filetype=obj','-relocation-model=pic',ll,'-o',obj],check=True,capture_output=True,timeout=30)
        subprocess.run(['cc','-shared',obj,'-o',so],check=True,capture_output=True,timeout=30)
        lib=ctypes.CDLL(str(so));rng=random.Random(86)
        edges=[L,L+1,L//2-1,L//2,L//2+1,-1,0,1,M//2-1,M//2,M//2+1,M-1,M]
        pairs=list(itertools.product(edges,edges))+[(rng.randint(L,M),rng.randint(L,M)) for _ in range(100)]
        for t,values in [('i64',pairs),('bool',list(itertools.product((False,True),edges+[rng.randint(L,M) for _ in range(100)])))]:
            fn='both__genesis_'+t;native=getattr(lib,'dur8_'+fn);native.argtypes=[ctypes.c_uint8 if t=='bool' else ctypes.c_int64,ctypes.c_int64,ctypes.POINTER(ctypes.c_int64)];native.restype=ctypes.c_int32
            for x,y in values:
                expected=compare(t,x,y)
                for pth in (src,ir):
                    result=json.loads(run(new,'run',pth,'--function',fn,'--arg',str(x).lower(),'--arg',y))
                    if expected is not None:assert result['outcome']=='returned' and result['value']=={'int':str(expected)},result;add('vm')
                    else:assert result['outcome']=='trapped' and 'overflow' in str(result).lower(),result;add('vm_trap')
                out=ctypes.c_int64(-123);status=native(x,y,ctypes.byref(out))
                if expected is not None:assert status==0 and out.value==expected;add('native')
                else:assert status==1 and out.value==-123;add('native_trap_no_store')
        for s in [
            "trait A{pure static int f(Self x);}impl A for int{static int f(int x){return x;}}int f<T>(T a){return A::auto::f(a);}int main(){return f::<int>(42);}",
            "trait A{pure static int f(Self x);}impl A for int{static int f(int x){return x;}}int f<T:A>(T a){return A::auto::f(A::auto::f(a));}int main(){return f::<int>(42);}",
            "trait A{pure static int f(Self x);}impl A for int{static int f(int x){return x;}}int f<T:A>(T a){return A::auto::f(a);}int main(){return f::<bool>(true);}",
            "trait A{pure static int f(Self x);}trait B{pure static int f(Self x);}impl A for int{static int f(int x){return x;}}impl B for bool{static int f(bool x){return 1;}}int f<T:A+B>(T a){return A::auto::f(a)+B::auto::f(a);}int main(){return f::<int>(42);}",
        ]:
            src.write_text(s);run(new,'ir',src,ok=False);add('negative')
    print(json.dumps({'profile':'genesis-typed-generic-static-trait-dispatch','compiler_sha256':H(new.read_bytes()),'reference_sha256':H(old.read_bytes()),'llc_sha256':H(llc.read_bytes()),'cases':sum(counts.values()),'counts':counts,'passed':True},indent=2,sort_keys=True))
