#!/usr/bin/env python3
"""Independent DURQ1 binary encoder, Python bigint model oracle and pin checks."""
import argparse, hashlib, json, os, random, struct, subprocess, tempfile
from pathlib import Path
MIN=-(1<<63);MAX=(1<<63)-1

def H(b):return hashlib.sha256(b).digest()
def err(n):return f'ERR {n}\n0\n'.encode()
def biases(b):return b''.join(struct.pack('<q',x) for x in b)
def encode(mode,flag,ni,nh,no,n1,d1,n2,d2,w1,w2,b1,b2):return b'DURQ1'+bytes([mode,flag,ni,nh,no])+struct.pack('<qqqq',n1,d1,n2,d2)+w1+w2+biases(b1)+biases(b2)
def request(pin,x):return b'DURI1'+pin+x
def calc(w,x,rows,cols,bias,n,d,relu):
    if n<0 or d<=0:raise ValueError(101)
    W=struct.unpack(f'{rows*cols}b',w);X=struct.unpack(f'{cols}b',x);out=[]
    for i in range(rows):
        total=sum(a*b for a,b in zip(W[i*cols:(i+1)*cols],X))+bias[i]
        if not MIN<=total<=MAX:raise ValueError(11)
        product=total*n
        if not MIN<=product<=MAX:raise ValueError(11)
        q=(abs(product)//d)*(-1 if product<0 else 1);out.append(max(0,q) if relu else q)
    return out

def int8(values):return bytes(max(-128,min(127,v))%256 for v in values)
def oracle(b,r):
    if not 38<=len(r)<=101 or r[:5]!=b'DURI1':return err(104)
    if not 60<=len(b)<=1578:return err(102)
    if H(b)!=r[5:37]:return err(103)
    if b[:5]!=b'DURQ1':return err(102)
    m,flag,ni,nh,no=b[5:10];x=r[37:]
    if not 1<=m<=4 or flag>1:return err(102)
    if not 1<=ni<=64 or not 1<=nh<=16 or not 1<=no<=16 or len(x)!=ni:return err(100)
    p1=42+ni*nh;p2=p1+nh*no;p3=p2+nh*8
    if len(b)!=p3+no*8:return err(100)
    n1,d1,n2,d2=struct.unpack_from('<qqqq',b,10);w1=b[42:p1];w2=b[p1:p2];b1=struct.unpack_from(f'<{nh}q',b,p2);b2=struct.unpack_from(f'<{no}q',b,p3)
    if n2<0 or d2<=0:return err(101)
    try:
        h=int8(calc(w1,x,nh,ni,b1,n1,d1,flag==1));y=calc(w2,h,no,nh,b2,n2,d2,m in (2,4));payload=biases(y) if m in (1,2) else int8(y)
        return b'RESULT '+(b'DURR1'+bytes([m,no])+payload).hex().encode()+b'\n0\n'
    except ValueError as ex:return err(ex.args[0])
def flip(x,i):return x[:i]+bytes([x[i]^1])+x[i+1:]
def main():
    assert __debug__
    p=argparse.ArgumentParser();p.add_argument('compiler',type=Path);p.add_argument('--source-dir',type=Path,default=Path(__file__).resolve().parents[3]/'examples/genesis/tensor');args=p.parse_args();compiler=args.compiler.resolve(strict=True);src=args.source_dir.resolve(strict=True)
    env=os.environ.copy();env.pop('DUR_STORAGE_ROOT',None);env.pop('DUR_NET_ADDR',None)
    with tempfile.TemporaryDirectory(prefix='dur-int8-model-') as td:
        root=Path(td);store=root/'store';store.mkdir();model=store/'model.durq';rq=store/'request.duri';suffix='.exe' if os.name=='nt' else '';binary=root/('quantized'+suffix)
        subprocess.run([compiler,'check',src/'quantized_model_demo.dur'],check=True,env=env,timeout=60)
        subprocess.run([compiler,'build',src/'quantized_model_demo.dur',binary],check=True,env=env,timeout=240)
        def run(e):
            c=subprocess.run([binary],check=True,capture_output=True,env=e,timeout=10);assert not c.stderr,c;return c.stdout
        assert run(env)==b'-1\n';tenv=dict(env,DUR_STORAGE_ROOT=str(store));assert run(tenv)==b'-2\n';model.write_bytes(b'');assert run(tenv)==b'-3\n';counts={};values=0
        def test(b,r):
            nonlocal values
            expected=oracle(b,r);model.write_bytes(b);rq.write_bytes(r);actual=run(tenv);assert actual==expected,(b.hex(),r.hex(),expected,actual);assert model.read_bytes()==b and rq.read_bytes()==r;k={1:'i64',2:'relu_i64',3:'int8',4:'relu_int8'}[b[5]] if actual.startswith(b'RESULT') else actual.splitlines()[0].decode();counts[k]=counts.get(k,0)+1
            if actual.startswith(b'RESULT'):values+=b[9]
        rng=random.Random(55)
        for ni in [1,2,7,16,63,64]:
            for nh in [1,2,7,16]:
                for no in [1,3,16]:
                    w1=rng.randbytes(ni*nh);w2=rng.randbytes(nh*no);x=rng.randbytes(ni);b1=[rng.randrange(-300,301) for _ in range(nh)];b2=[rng.randrange(-300,301) for _ in range(no)]
                    for flag in [0,1]:
                        for m in range(1,5):
                            b=encode(m,flag,ni,nh,no,3,7,5,9,w1,w2,b1,b2);r=request(H(b),x);test(b,r);test(b,request(H(b),rng.randbytes(ni)));test(flip(b,42),r)
        for m in range(1,5):
            for flag in [0,1]:
                for b1,b2,n1,d1,n2,d2 in [(MIN,0,1,1,1,1),(MAX,0,1,1,1,1),(0,MAX,1,1,1,1),(0,MIN,1,1,1,1),(0,0,MAX,MAX,MAX,MAX),(MAX,0,0,1,0,1),(-3,3,3,2,3,2),(0,0,-1,1,1,1),(0,0,1,0,1,1),(0,0,1,1,-1,1),(0,0,1,1,1,0)]:
                    b=encode(m,flag,1,1,1,n1,d1,n2,d2,b'\x01',b'\x01',[b1],[b2]);test(b,request(H(b),b'\x01'))
        b=encode(1,0,1,1,1,1,1,1,1,b'\x01',b'\x01',[0],[0]);r=request(H(b),b'\x01')
        for bad in [b'',b'DURQ1',bytes(1579),b+b'\x00',b[:-1],b'NOPE!'+b[5:],b[:5]+b'\x00'+b[6:],b[:6]+b'\x02'+b[7:],b[:7]+b'\x00'+b[8:],b[:8]+b'\x11'+b[9:],b[:9]+b'\x00'+b[10:]]:test(bad,request(H(bad),b'\x01'))
        for bad in [b'',b'DURI1',bytes(102),b'NOPE!'+r[5:],r+b'\x01',r[:-1],flip(r,5)]:test(b,bad)
        print(json.dumps({'profile':'native-dur-next-durq1-model','compiler_sha256':H(compiler.read_bytes()).hex(),'native_sha256':H(binary.read_bytes()).hex(),'source_sha256':{n:H((src/n).read_bytes()).hex() for n in ('quantized_model.dur','quantized_model_demo.dur','quantized_two_layer.dur')},'cases':sum(counts.values()),'output_scalars':values,'counts':counts,'authority_checks':3,'passed':True},indent=2,sort_keys=True))
if __name__=='__main__':main()
