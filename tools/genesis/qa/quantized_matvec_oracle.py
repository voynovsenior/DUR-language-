#!/usr/bin/env python3
"""Independent Python bigint oracle for native signed int8 matvec."""
import argparse, hashlib, json, os, random, struct, subprocess, tempfile
from pathlib import Path
MIN=-(1<<63);MAX=(1<<63)-1

def H(b):return hashlib.sha256(b).hexdigest()
def err(n):return f'ERR {n}\n0\n'.encode()
def frame(mode,r,c,num,den,w,a):return b'DQM1'+bytes([mode,r,c])+struct.pack('<qq',num,den)+w+a
def oracle(b):
    if not 23<=len(b)<=1111 or b[:4]!=b'DQM1':return err(102)
    m,r,c=b[4:7];num,den=struct.unpack_from('<qq',b,7)
    if not 1<=r<=16 or not 1<=c<=64 or len(b)!=23+r*c+c:return err(100)
    if m==1:
        if (num,den)!=(1,1):return err(102)
    elif m==2:
        if num<0 or den<=0:return err(101)
    else:return err(102)
    w=struct.unpack_from(f'{r*c}b',b,23);a=struct.unpack_from(f'{c}b',b,23+r*c)
    values=[]
    for i in range(r):
        dot=sum(x*y for x,y in zip(w[i*c:(i+1)*c],a));product=dot*num
        if not MIN<=product<=MAX:return err(11)
        q=(abs(product)//den)*(-1 if product<0 else 1);values.append(str(q))
    return (f'OK {r}\n'+'\n'.join(values)+'\n0\n').encode()
def main():
    assert __debug__
    p=argparse.ArgumentParser();p.add_argument('compiler',type=Path);p.add_argument('--source-dir',type=Path,default=Path(__file__).resolve().parents[3]/'examples/genesis/tensor');args=p.parse_args();compiler=args.compiler.resolve(strict=True);src=args.source_dir.resolve(strict=True)
    env=os.environ.copy();env.pop('DUR_STORAGE_ROOT',None);env.pop('DUR_NET_ADDR',None)
    with tempfile.TemporaryDirectory(prefix='dur-int8-') as td:
        root=Path(td);store=root/'store';store.mkdir();case=store/'quantized.dqm';binary=root/('quantized.exe' if os.name=='nt' else 'quantized')
        subprocess.run([compiler,'check',src/'quantized_demo.dur'],check=True,env=env,timeout=60)
        subprocess.run([compiler,'build',src/'quantized_demo.dur',binary],check=True,env=env,timeout=240)
        def run(e):
            c=subprocess.run([binary],check=True,capture_output=True,env=e,timeout=10);assert not c.stderr,c;return c.stdout
        assert run(env)==b'-1\n';tenv=dict(env,DUR_STORAGE_ROOT=str(store));assert run(tenv)==b'-2\n';counts={};values=0
        def test(data):
            nonlocal values
            expected=oracle(data);case.write_bytes(data);actual=run(tenv);assert actual==expected,(data.hex(),expected,actual);assert case.read_bytes()==data;k='raw' if actual.startswith(b'OK') and data[4]==1 else 'scaled' if actual.startswith(b'OK') else actual.splitlines()[0].decode();counts[k]=counts.get(k,0)+1
            if actual.startswith(b'OK'):values+=int(actual.splitlines()[0].split()[1])
        rng=random.Random(52)
        for r in range(1,17):
            for c in [1,2,3,7,8,15,16,31,32,63,64]:
                w=rng.randbytes(r*c);a=rng.randbytes(c)
                for m,num,den in [(1,1,1),(2,0,1),(2,1,3),(2,1000,7),(2,MAX,MAX),(2,rng.randrange(1,10**9),rng.randrange(1,1001))]:test(frame(m,r,c,num,den,w,a))
        edges=[-128,-127,-2,-1,0,1,2,126,127]
        for w in edges:
            for a in edges:
                for num,den in [(1,1),(3,2),(MAX,1),(2**62,3),(0,MAX),(MAX,MAX)]:test(frame(2,1,1,num,den,bytes([w%256]),bytes([a%256])))
        for w,a in [(128,128),(128,127),(127,127),(255,1),(0,255)]:
            test(frame(1,16,64,1,1,bytes([w])*1024,bytes([a])*64));test(frame(2,16,64,MAX,MAX,bytes([w])*1024,bytes([a])*64))
        for num,den in [(-1,1),(MIN,1),(1,0),(1,-1),(1,MIN)]:test(frame(2,1,1,num,den,b'\x01',b'\x01'))
        for r,c in [(0,1),(1,0),(17,1),(1,65),(255,255)]:test(frame(1,r,c,1,1,b'',b''))
        for bad in [b'',b'DQM1',b'NOPE'+bytes(20),frame(1,1,1,1,1,b'\x00',b''),frame(1,1,1,1,1,b'\x00',b'\x00\x00'),frame(1,1,1,0,1,b'\x00',b'\x00'),frame(3,1,1,1,1,b'\x00',b'\x00'),bytes(1112)]:test(bad)
        print(json.dumps({'profile':'native-dur-next-qint8-matvec','compiler_sha256':H(compiler.read_bytes()),'native_sha256':H(binary.read_bytes()),'source_sha256':{n:H((src/n).read_bytes()) for n in ('tensor.dur','quantized_matvec.dur','quantized_demo.dur')},'cases':sum(counts.values()),'output_scalars':values,'counts':counts,'authority_checks':2,'passed':True},indent=2,sort_keys=True))
if __name__=='__main__':main()
