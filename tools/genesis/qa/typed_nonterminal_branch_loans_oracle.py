#!/usr/bin/env python3
"""Independent bigint and Bool VM/LLVM tests of selected scalar branch loan continuation."""
import argparse,ctypes,hashlib,itertools,json,random,subprocess,tempfile
from pathlib import Path
H=lambda b:hashlib.sha256(b).hexdigest()
M=2**63-1;L=-2**63
SOURCE="int choose(int n,int y,bool b){mut int x=n;if(b){mut ref int p=mut ref x;*p=*p+y;}else{mut ref int p=mut ref x;*p=*p-y;}return x+1;}bool flag(bool x,bool c){mut bool q=x;if(c){mut ref bool p=mut ref q;*p=!*p;}else{ref bool p=ref q;bool old=*p;}return q;}int main(){if(flag(false,true)){return choose(20,21,true);}else{return 0;}}"
if __name__=='__main__':
    assert __debug__
    p=argparse.ArgumentParser()
    for arg in ('candidate','reference','llc'):p.add_argument('--'+arg,type=Path,required=True)
    a=p.parse_args();new,old,llc=[x.resolve(strict=True) for x in (a.candidate,a.reference,a.llc)];counts={}
    def add(k):counts[k]=counts.get(k,0)+1
    def run(c,*args,ok=True):
        p=subprocess.run([c,'typed',*map(str,args)],capture_output=True,timeout=15)
        assert (p.returncode==0)==ok,(args,p.stderr,p.stdout);return p.stdout if ok else p.stderr
    def expected(x,y,b):
        z=x+y if b else x-y
        return z+1 if L<=z<=M and z<M else None
    with tempfile.TemporaryDirectory(prefix='dur-nonterminal-loan-') as td:
        root=Path(td);src=root/'sample.dur';ir=root/'sample.durir';rec=root/'recover.dur'
        for s in ['int main(){return 42;}','int main(){mut int x=20;mut ref int p=mut ref x;*p=*p+22;return x;}',
                  'int main(){int x=21;ref int p=ref x;ref int q=ref p;return *p+*q;}',
                  'int main(){mut int x=20;{mut ref int p=mut ref x;*p=*p+22;}return x;}',
                  'int main(){mut int x=20;if(true){mut ref int p=mut ref x;*p=*p+22;return *p;}else{ref int p=ref x;return 1/(*p-20);}}',
                  'int f(bool b){mut int x=20;if(b){x=42;}else{x=0;}return x;}int main(){return f(true);}']:
            src.write_text(s);assert run(new,'ir',src)==run(old,'ir',src);add('prior_wire')
        src.write_text(SOURCE);run(old,'ir',src,ok=False);add('prior_refusal')
        wire=run(new,'ir',src);assert wire==run(new,'ir',src);ir.write_bytes(wire);rec.write_bytes(run(new,'recover',ir))
        ll=root/'sample.ll';ll.write_bytes(run(new,'llvm',src,'--target','x86_64-linux'));obj=root/'sample.o';so=root/'sample.so'
        subprocess.run([llc,'-filetype=obj','-relocation-model=pic',ll,'-o',obj],check=True,capture_output=True,timeout=30)
        subprocess.run(['cc','-shared',obj,'-o',so],check=True,capture_output=True,timeout=30)
        lib=ctypes.CDLL(str(so));native=lib.dur8_choose;native.argtypes=[ctypes.c_int64,ctypes.c_int64,ctypes.c_uint8,ctypes.POINTER(ctypes.c_int64)];native.restype=ctypes.c_int32
        edges=[L,L+1,-1,0,1,20,M-1,M];rng=random.Random(89)
        values=list(itertools.product(edges,edges,(False,True)))+[(rng.randint(L,M),rng.randint(L,M),bool(rng.randrange(2))) for _ in range(150)]
        for x,y,b in values:
            want=expected(x,y,b)
            for path in (src,ir,rec):
                result=json.loads(run(new,'run',path,'--function','choose','--arg',x,'--arg',y,'--arg',str(b).lower(),'--trace',128))
                entries=[e for e in result['trace'] if e['function'].startswith('genesis_loan_arm_') and e['pc']==0 and e['phase']=='before'];assert len(entries)==1 and entries[0]['function'].endswith('_0' if b else '_1'),entries;add('selected_helper')
                if want is not None:assert result['outcome']=='returned' and result['value']=={'int':str(want)},result;add('vm')
                else:assert result['outcome']=='trapped' and 'overflow' in str(result).lower(),result;add('vm_trap')
            out=ctypes.c_int64(-123);status=native(x,y,int(b),ctypes.byref(out))
            if want is not None:assert status==0 and out.value==want;add('native')
            else:assert status==1 and out.value==-123;add('native_trap_no_store')
        flag=lib.dur8_flag;flag.argtypes=[ctypes.c_uint8,ctypes.c_uint8,ctypes.POINTER(ctypes.c_uint8)];flag.restype=ctypes.c_int32
        for x,b in itertools.product((False,True),repeat=2):
            want=not x if b else x
            for path in (src,ir,rec):
                result=json.loads(run(new,'run',path,'--function','flag','--arg',str(x).lower(),'--arg',str(b).lower()))
                assert result['value']=={'bool':want},result;add('vm_bool')
            out=ctypes.c_uint8(99);assert flag(int(x),int(b),ctypes.byref(out))==0 and out.value==int(want);add('native_bool')
        for s in [
            "int main(){mut int x=1;if(false){mut ref int p=mut ref x;x=2;int a=*p;}else{x=3;}return x;}",
            "int main(){mut int x=1;if(true){mut ref int p=mut ref x;*p=2;}else{x=3;}return *p;}",
            "int main(){mut int x=1;if(true){mut ref int p=mut ref x;*p=2;}else{x=3;}mut ref int q=mut ref x;return *q;}",
            "int main(){mut int x=1;if(true){mut ref int p=mut ref x;*p=2;}else{x=3;}if(true){mut ref int q=mut ref x;*q=42;}else{x=0;}return x;}",
        ]:
            src.write_text(s);err=run(new,'ir',src,ok=False)
            if 'if(false)' in s:assert b'DUR-O002' in err,err
            add('negative')
    print(json.dumps({'profile':'genesis-typed-nonterminal-branch-loans','compiler_sha256':H(new.read_bytes()),'reference_sha256':H(old.read_bytes()),'llc_sha256':H(llc.read_bytes()),'cases':sum(counts.values()),'counts':counts,'passed':True},indent=2,sort_keys=True))
