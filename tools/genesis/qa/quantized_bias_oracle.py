#!/usr/bin/env python3
"""Independent Python bigint oracle for signed-int8 bias/activation/requantization."""
import argparse, hashlib, json, os, random, struct, subprocess, tempfile
from pathlib import Path
MIN=-(1<<63);MAX=(1<<63)-1

def H(b):return hashlib.sha256(b).hexdigest()
def err(n):return f'ERR {n}\n0\n'.encode()
def frame(mode,r,c,num,den,w,a,bias):return b'DQB1'+bytes([mode,r,c])+struct.pack('<qq',num,den)+w+a+b''.join(struct.pack('<q',x) for x in bias)
def oracle(b):
    if not 23<=len(b)<=1239 or b[:4]!=b'DQB1':return err(102)
    m,r,c=b[4:7];num,den=struct.unpack_from('<qq',b,7)
    if not 1<=r<=16 or not 1<=c<=64 or len(b)!=23+r*c+c+r*8:return err(100)
    if m not in (1,2,3,4):return err(102)
    if num<0 or den<=0:return err(101)
    w=struct.unpack_from(f'{r*c}b',b,23);a=struct.unpack_from(f'{c}b',b,23+r*c);bias=struct.unpack_from(f'<{r}q',b,23+r*c+c)
    values=[]
    for i in range(r):
        total=sum(x*y for x,y in zip(w[i*c:(i+1)*c],a))+bias[i]
        if not MIN<=total<=MAX:return err(11)
        product=total*num
        if not MIN<=product<=MAX:return err(11)
        q=(abs(product)//den)*(-1 if product<0 else 1)
        if m in (2,4):q=max(0,q)
        if m in (3,4):q=max(-128,min(127,q))
        values.append(q)
    if m in (3,4):return b'I8 '+bytes(x%256 for x in values).hex().encode()+b'\n0\n'
    return (f'I64 {r}\n'+'\n'.join(map(str,values))+'\n0\n').encode()
def main():
    assert __debug__
    p=argparse.ArgumentParser();p.add_argument('compiler',type=Path);p.add_argument('--source-dir',type=Path,default=Path(__file__).resolve().parents[3]/'examples/genesis/tensor');args=p.parse_args();compiler=args.compiler.resolve(strict=True);src=args.source_dir.resolve(strict=True)
    env=os.environ.copy();env.pop('DUR_STORAGE_ROOT',None);env.pop('DUR_NET_ADDR',None)
    with tempfile.TemporaryDirectory(prefix='dur-int8-bias-') as td:
        root=Path(td);store=root/'store';store.mkdir();case=store/'quantized.dqb';suffix='.exe' if os.name=='nt' else '';binary=root/('quantized'+suffix);checks=root/('checks'+suffix)
        for name,out in [('quantized_bias_demo.dur',binary),('quantized_bias_checks.dur',checks)]:
            subprocess.run([compiler,'check',src/name],check=True,env=env,timeout=60)
            subprocess.run([compiler,'build',src/name,out],check=True,env=env,timeout=240)
        c=subprocess.run([checks],check=True,capture_output=True,env=env,timeout=10);assert not c.stderr and c.stdout==b'42\n',c
        def run(e):
            c=subprocess.run([binary],check=True,capture_output=True,env=e,timeout=10);assert not c.stderr,c;return c.stdout
        assert run(env)==b'-1\n';tenv=dict(env,DUR_STORAGE_ROOT=str(store));assert run(tenv)==b'-2\n';counts={};values=0
        def test(data):
            nonlocal values
            expected=oracle(data);case.write_bytes(data);actual=run(tenv);assert actual==expected,(data.hex(),expected,actual);assert case.read_bytes()==data;k={1:'i64',2:'relu_i64',3:'int8_clamp',4:'relu_int8_clamp'}[data[4]] if actual.startswith((b'I64',b'I8')) else actual.splitlines()[0].decode();counts[k]=counts.get(k,0)+1
            if actual.startswith((b'I64',b'I8')):values+=data[5]
        rng=random.Random(53)
        for r in range(1,17):
            for c in [1,2,3,7,8,15,16,31,32,63,64]:
                w=rng.randbytes(r*c);a=rng.randbytes(c);bias=[rng.randrange(-100000,100001) for _ in range(r)]
                for m in range(1,5):
                    for num,den in [(1,1),(3,7),(MAX,MAX)]:test(frame(m,r,c,num,den,w,a,bias))
        for w,a in [(1,1),(255,1),(128,128),(128,127),(0,255)]:
            for bias in [MIN,MIN+1,-129,-128,-127,-3,-1,0,1,3,126,127,128,MAX-1,MAX]:
                for m in range(1,5):
                    for num,den in [(1,1),(0,1),(3,2),(MAX,MAX)]:test(frame(m,1,1,num,den,bytes([w]),bytes([a]),[bias]))
        for m in range(1,5):
            test(frame(m,2,1,1,1,b'\x00\x01',b'\x01',[0,MAX]));test(frame(m,2,1,3,2,b'\x00\x00',b'\x00',[-3,3]));test(frame(m,2,1,0,1,b'\x00\xff',b'\x01',[0,MIN]))
        for num,den in [(-1,1),(MIN,1),(1,0),(1,-1),(1,MIN)]:test(frame(3,1,1,num,den,b'\x01',b'\x01',[0]))
        for r,c in [(0,1),(1,0),(17,1),(1,65),(255,255)]:test(frame(1,r,c,1,1,b'',b'',[]))
        for bad in [b'',b'DQB1',b'NOPE'+bytes(20),frame(1,1,1,1,1,b'\x00',b'',[]),frame(1,1,1,1,1,b'\x00',b'\x00',[]),frame(1,1,1,1,1,b'\x00',b'\x00',[0,0]),frame(5,1,1,1,1,b'\x00',b'\x00',[0]),bytes(1240)]:test(bad)
        print(json.dumps({'profile':'native-dur-next-qint8-bias-activation','compiler_sha256':H(compiler.read_bytes()),'native_sha256':H(binary.read_bytes()),'source_sha256':{n:H((src/n).read_bytes()) for n in ('tensor.dur','quantized_matvec.dur','quantized_bias.dur','quantized_bias_checks.dur','quantized_bias_demo.dur')},'cases':sum(counts.values()),'output_scalars':values,'counts':counts,'direct_api_and_authority_checks':3,'passed':True},indent=2,sort_keys=True))
if __name__=='__main__':main()
