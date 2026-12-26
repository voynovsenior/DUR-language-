#!/usr/bin/env python3
"""Independent native and VM outcomes for inherited scalar trait defaults."""
import argparse,ctypes,hashlib,json,random,subprocess,tempfile
from pathlib import Path
H=lambda b:hashlib.sha256(b).hexdigest()
M=2**63-1;L=-2**63
HEADER='trait A{pure static int inc(Self x);pure static int twice(Self x){return A::Self::inc(x)+A::Self::inc(x);}}impl A for int{static int inc(int x){return x+1;}}'
if __name__=='__main__':
    assert __debug__
    p=argparse.ArgumentParser()
    for arg in ('candidate','reference','llc'):p.add_argument('--'+arg,type=Path,required=True)
    a=p.parse_args();new,old,llc=[x.resolve(strict=True) for x in (a.candidate,a.reference,a.llc)];counts={}
    def add(k):counts[k]=counts.get(k,0)+1
    def run(c,*args,ok=True):
        p=subprocess.run([c,'typed',*map(str,args)],capture_output=True,timeout=15)
        assert (p.returncode==0)==ok,(args,p.stderr,p.stdout);return p.stdout
    with tempfile.TemporaryDirectory(prefix='dur-static-default-') as td:
        root=Path(td);src=root/'sample.dur';ir=root/'sample.durir'
        for s in ['int main(){return 42;}','trait A{pure static int f(Self x);}impl A for int{static int f(int x){return x;}}int main(){return A::int::f(42);}',
                  'trait A{pure static int f(Self x);}trait B{pure static int f(Self x);}impl A for int{static int f(int x){return x;}}impl B for int{static int f(int x){return A::int::f(x);}}int main(){return B::int::f(42);}']:
            src.write_text(s);assert run(new,'ir',src)==run(old,'ir',src);add('prior_wire')
        src.write_text(HEADER+'int main(){return A::int::twice(20);}')
        run(old,'ir',src,ok=False);add('prior_refusal')
        wire=run(new,'ir',src);assert wire==run(new,'ir',src);ir.write_bytes(wire)
        ll=root/'sample.ll';ll.write_bytes(run(new,'llvm',src,'--target','x86_64-linux'));obj=root/'sample.o';so=root/'sample.so'
        subprocess.run([llc,'-filetype=obj','-relocation-model=pic',ll,'-o',obj],check=True,capture_output=True,timeout=30)
        subprocess.run(['cc','-shared',obj,'-o',so],check=True,capture_output=True,timeout=30)
        lib=ctypes.CDLL(str(so));native=lib.dur8___genesis_trait_A_i64_twice;native.argtypes=[ctypes.c_int64,ctypes.POINTER(ctypes.c_int64)];native.restype=ctypes.c_int32
        rng=random.Random(85)
        values=[L,L+1,L//2-2,L//2-1,L//2,L//2+1,-1,0,1,20,M//2-1,M//2,M//2+1,M-1,M]+[rng.randint(L,M) for _ in range(250)]
        for x in values:
            expected=2*(x+1);valid=L<=expected<=M and x<M
            for pth in (src,ir):
                result=json.loads(run(new,'run',pth,'--function','__genesis_trait_A_i64_twice','--arg',x))
                if valid:assert result['outcome']=='returned' and result['value']=={'int':str(expected)},result;add('vm')
                else:assert result['outcome']=='trapped' and 'overflow' in str(result).lower(),result;add('vm_trap')
            out=ctypes.c_int64(-123);status=native(x,ctypes.byref(out))
            if valid:assert status==0 and out.value==expected;add('native')
            else:assert status==1 and out.value==-123;add('native_trap_no_store')
        src.write_text('trait A{pure static Self f(Self x){return x;}}impl A for int{}impl A for bool{static bool f(bool x){return !x;}}int main(){if(A::bool::f(false)){return A::int::f(42);}else{return 0;}}')
        assert json.loads(run(new,'run',src))['value']=={'int':'42'};add('override_and_inherit')
        for s in ['trait A{pure static Self f(Self x){return 42;}}impl A for bool{static bool f(bool x){return x;}}int main(){if(A::bool::f(true)){return 42;}else{return 0;}}',
                  'trait A{pure static int f(Self x){return print_text("x");}}impl A for int{static int f(int x){return x;}}int main(){return A::int::f(42);}',
                  'trait A{pure static int f(Self x){mut int a=1;return a;}}impl A for int{static int f(int x){return x;}}int main(){return A::int::f(42);}',
                  'trait A{pure static int f(Self x){return A::Self::f(x);}}impl A for int{}int main(){return A::int::f(42);}']:
            src.write_text(s);run(new,'ir',src,ok=False);add('negative')
    print(json.dumps({'profile':'genesis-typed-scalar-static-defaults','compiler_sha256':H(new.read_bytes()),'reference_sha256':H(old.read_bytes()),'llc_sha256':H(llc.read_bytes()),'cases':sum(counts.values()),'counts':counts,'passed':True},indent=2,sort_keys=True))
