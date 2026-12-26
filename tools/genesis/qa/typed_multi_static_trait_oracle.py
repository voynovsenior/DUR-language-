#!/usr/bin/env python3
"""Independent arithmetic and LLVM x64 execution for bounded named traits."""
import argparse,ctypes,hashlib,itertools,json,random,subprocess,tempfile
from pathlib import Path
H=lambda b:hashlib.sha256(b).hexdigest()
M=2**63-1; L=-2**63
HEADER='trait Math{pure static int calc(Self x,int y);}trait Flag{pure static int calc(Self x,int y);}impl Math for int{static int calc(int x,int y){return x+y;}}impl Flag for bool{static int calc(bool x,int y){if(x){return Math::int::calc(y,1);}else{return Math::int::calc(y,0);}}}'
SOURCE=HEADER+'int main(){return Flag::bool::calc(true,41);}'
if __name__=='__main__':
    assert __debug__
    p=argparse.ArgumentParser()
    for arg in ('candidate','reference','llc'):p.add_argument('--'+arg,type=Path,required=True)
    a=p.parse_args();new,old,llc=[x.resolve(strict=True) for x in (a.candidate,a.reference,a.llc)]
    counts={}
    def add(k):counts[k]=counts.get(k,0)+1
    def run(c,*args,ok=True):
        p=subprocess.run([c,'typed',*map(str,args)],capture_output=True,timeout=15)
        assert (p.returncode==0)==ok,(args,p.stderr,p.stdout);return p.stdout
    with tempfile.TemporaryDirectory(prefix='dur-multi-trait-') as td:
        root=Path(td);src=root/'sample.dur';ir=root/'sample.durir'
        prior=['int main(){return 42;}','T keep<T>(T a){return a;}int main(){return keep::<int>(42);}',
          'trait A{}impl A for int{} T keep<T:A>(T a){return a;}int main(){return keep::<int>(42);}',
          'trait A{pure static int f(Self x);}impl A for int{static int f(int x){return x;}}int main(){return A::int::f(42);}',
          'trait A{pure static int f(Self x);pure static int g(Self x);}impl A for int{static int f(int x){return x;}static int g(int x){return A::int::f(x);}}int main(){return A::int::g(42);}']
        for s in prior:
            src.write_text(s);assert run(new,'ir',src)==run(old,'ir',src);add('prior_wire')
        src.write_text(SOURCE);run(old,'ir',src,ok=False);add('prior_refusal')
        wire=run(new,'ir',src);assert wire==run(new,'ir',src);ir.write_bytes(wire)
        ll=root/'sample.ll';ll.write_bytes(run(new,'llvm',src,'--target','x86_64-linux'));obj=root/'sample.o';so=root/'sample.so'
        subprocess.run([llc,'-filetype=obj','-relocation-model=pic',ll,'-o',obj],check=True,capture_output=True,timeout=30)
        subprocess.run(['cc','-shared',obj,'-o',so],check=True,capture_output=True,timeout=30)
        lib=ctypes.CDLL(str(so));native=lib.dur8___genesis_trait_Flag_bool_calc;native.argtypes=[ctypes.c_uint8,ctypes.c_int64,ctypes.POINTER(ctypes.c_int64)];native.restype=ctypes.c_int32
        rng=random.Random(84)
        values=[L,L+1,-1,0,1,41,M-1,M]+[rng.randint(L,M) for _ in range(120)]
        for flag,x in itertools.product((False,True),values):
            expected=x+int(flag)
            for pth in (src,ir):
                result=json.loads(run(new,'run',pth,'--function','__genesis_trait_Flag_bool_calc','--arg',str(flag).lower(),'--arg',x))
                if expected<=M:
                    assert result['outcome']=='returned' and result['value']=={'int':str(expected)},result;add('vm')
                else:
                    assert result['outcome']=='trapped' and 'overflow' in str(result).lower(),result;add('vm_trap')
            out=ctypes.c_int64(-123)
            status=native(int(flag),x,ctypes.byref(out))
            if expected<=M:assert status==0 and out.value==expected;add('native')
            else:assert status==1 and out.value==-123;add('native_trap_no_store')
        # Four named traits, equal method spelling, explicit calls across the chain.
        def chain(n):
            names='ABCDX'[:n]
            return ''.join(f'trait {t}{{pure static int f(Self x);}}' for t in names)+''.join(f'impl {t} for int{{static int f(int x){{return '+('x+1' if i==0 else f'{names[i-1]}::int::f(x)+1')+';}}' for i,t in enumerate(names))+f'int main(){{return {names[-1]}::int::f(38);}}'
        src.write_text(chain(4));result=json.loads(run(new,'run',src));assert result['value']=={'int':'42'};add('four_traits')
        src.write_text(chain(5));run(new,'ir',src,ok=False);add('negative')
        for s in [HEADER+'int main(){return Math::int::calc(41,1);}',HEADER+'int main(){return Flag::int::calc(41,1);}',HEADER+'int main(){return Flag::bool::calc(41,1);}',HEADER+'int __genesis_trait_Flag_bool_calc(int x){return x;}int main(){return Flag::bool::calc(true,41);}', 'trait A{pure static int f(Self x);}trait B{pure static int f(Self x);}impl A for int{static int f(int x){return B::int::f(x);}}impl B for int{static int f(int x){return A::int::f(x);}}int main(){return A::int::f(42);}']:
            src.write_text(s);run(new,'ir',src,ok=False);add('negative')
    print(json.dumps({'profile':'genesis-typed-multiple-static-traits','compiler_sha256':H(new.read_bytes()),'reference_sha256':H(old.read_bytes()),'llc_sha256':H(llc.read_bytes()),'cases':sum(counts.values()),'counts':counts,'passed':True},indent=2,sort_keys=True))
