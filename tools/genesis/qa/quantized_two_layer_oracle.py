#!/usr/bin/env python3
"""Independent Python bigint reference with actual separate-stage cross-checks."""
import argparse, hashlib, json, os, random, struct, subprocess, tempfile
from pathlib import Path
MIN=-(1<<63);MAX=(1<<63)-1

def H(b):return hashlib.sha256(b).hexdigest()
def err(n):return f'ERR {n}\n0\n'.encode()
def biases(b):return b''.join(struct.pack('<q',x) for x in b)
def frame(mode,flag,ni,nh,no,n1,d1,n2,d2,w1,w2,x,b1,b2):return b'DQN1'+bytes([mode,flag,ni,nh,no])+struct.pack('<qqqq',n1,d1,n2,d2)+w1+w2+x+biases(b1)+biases(b2)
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
def format_i64(values):return (f'I64 {len(values)}\n'+'\n'.join(map(str,values))+'\n0\n').encode()
def oracle(b):
    if not 41<=len(b)<=1641 or b[:4]!=b'DQN1':return err(102)
    m,flag,ni,nh,no=b[4:9]
    if not 1<=m<=5 or flag>1:return err(102)
    if not 1<=ni<=64 or not 1<=nh<=16 or not 1<=no<=16:return err(100)
    p1=41+ni*nh;p2=p1+nh*no;p3=p2+ni;p4=p3+nh*8
    if len(b)!=p4+no*8:return err(100)
    n1,d1,n2,d2=struct.unpack_from('<qqqq',b,9);w1=b[41:p1];w2=b[p1:p2];x=b[p2:p3];b1=struct.unpack_from(f'<{nh}q',b,p3);b2=struct.unpack_from(f'<{no}q',b,p4)
    if m==5:
        if (n2,d2)!=(1,1):return err(102)
    elif n2<0 or d2<=0:return err(101)
    try:
        h=int8(calc(w1,x,nh,ni,b1,n1,d1,flag==1))
        if m==5:return b'HIDDEN '+h.hex().encode()+b'\n0\n'
        y=calc(w2,h,no,nh,b2,n2,d2,m in (2,4))
        return b'I8 '+int8(y).hex().encode()+b'\n0\n' if m in (3,4) else format_i64(y)
    except ValueError as ex:return err(ex.args[0])
def main():
    assert __debug__
    p=argparse.ArgumentParser();p.add_argument('compiler',type=Path);p.add_argument('--source-dir',type=Path,default=Path(__file__).resolve().parents[3]/'examples/genesis/tensor');args=p.parse_args();compiler=args.compiler.resolve(strict=True);src=args.source_dir.resolve(strict=True)
    env=os.environ.copy();env.pop('DUR_STORAGE_ROOT',None);env.pop('DUR_NET_ADDR',None)
    with tempfile.TemporaryDirectory(prefix='dur-int8-two-layer-') as td:
        root=Path(td);store=root/'store';store.mkdir();case=store/'quantized.dqn';previous_case=store/'quantized.dqb';suffix='.exe' if os.name=='nt' else '';binary=root/('quantized'+suffix);previous=root/('previous'+suffix)
        for name,out in [('quantized_two_layer_demo.dur',binary),('quantized_bias_demo.dur',previous)]:
            subprocess.run([compiler,'check',src/name],check=True,env=env,timeout=60)
            subprocess.run([compiler,'build',src/name,out],check=True,env=env,timeout=240)
        def run(binary,e):
            c=subprocess.run([binary],check=True,capture_output=True,env=e,timeout=10);assert not c.stderr,c;return c.stdout
        assert run(binary,env)==b'-1\n';tenv=dict(env,DUR_STORAGE_ROOT=str(store));assert run(binary,tenv)==b'-2\n';counts={};values=0;cross=0
        def test(data):
            nonlocal values
            expected=oracle(data);case.write_bytes(data);actual=run(binary,tenv);assert actual==expected,(data.hex(),expected,actual);assert case.read_bytes()==data;k={1:'i64',2:'relu_i64',3:'int8',4:'relu_int8',5:'hidden_int8'}[data[4]] if actual.startswith((b'I64',b'I8',b'HIDDEN')) else actual.splitlines()[0].decode();counts[k]=counts.get(k,0)+1
            if actual.startswith((b'I64',b'I8',b'HIDDEN')):values+=data[7] if data[4]==5 else data[8]
            return actual
        def previous_run(mode,r,c,num,den,w,a,bias):
            data=b'DQB1'+bytes([mode,r,c])+struct.pack('<qq',num,den)+w+a+biases(bias);previous_case.write_bytes(data);actual=run(previous,tenv);assert previous_case.read_bytes()==data;return actual
        rng=random.Random(54)
        shapes=[(ni,nh,no) for ni in [1,2,7,16,63,64] for nh in [1,2,7,16] for no in [1,3,16]]
        for ni,nh,no in shapes:
            w1=rng.randbytes(ni*nh);w2=rng.randbytes(nh*no);x=rng.randbytes(ni);b1=[rng.randrange(-300,301) for _ in range(nh)];b2=[rng.randrange(-300,301) for _ in range(no)]
            for flag in [0,1]:
                n1,d1=3,7;n2,d2=5,9
                hidden=test(frame(5,flag,ni,nh,no,n1,d1,1,1,w1,w2,x,b1,b2));h=bytes.fromhex(hidden.splitlines()[0][7:].decode());assert previous_run(3+flag,nh,ni,n1,d1,w1,x,b1)==hidden.replace(b'HIDDEN ',b'I8 ',1);cross+=1
                for m in range(1,5):
                    out=test(frame(m,flag,ni,nh,no,n1,d1,n2,d2,w1,w2,x,b1,b2));assert previous_run(m,no,nh,n2,d2,w2,h,b2)==out;cross+=1
                    test(frame(m,flag,ni,nh,no,1,1,MAX,MAX,w1,w2,x,b1,b2))
        for flag in [0,1]:
            for m in range(1,5):
                for b1,b2,n1,d1,n2,d2 in [(MIN,0,1,1,1,1),(MAX,0,1,1,1,1),(-129,MAX,1,1,1,1),(127,MIN,1,1,1,1),(0,0,MAX,MAX,MAX,MAX),(MAX,0,0,1,0,1),(-3,3,3,2,3,2),(0,0,-1,1,1,1),(0,0,1,0,1,1),(0,0,1,1,-1,1),(0,0,1,1,1,0)]:test(frame(m,flag,1,1,1,n1,d1,n2,d2,b'\x01',b'\x01',b'\x01',[b1],[b2]))
        valid=frame(1,0,1,1,1,1,1,1,1,b'\x01',b'\x01',b'\x01',[0],[0]);
        for b in [b'',b'DQN1',bytes(1642),valid+b'\x00',valid[:-1],b'NOPE'+valid[4:],valid[:4]+b'\x00'+valid[5:],valid[:5]+b'\x02'+valid[6:],valid[:6]+b'\x00'+valid[7:],valid[:7]+b'\x11'+valid[8:],valid[:8]+b'\x00'+valid[9:],frame(5,0,1,1,1,1,1,0,1,b'\x01',b'\x01',b'\x01',[0],[0])]:test(b)
        print(json.dumps({'profile':'native-dur-next-qint8-two-layer','compiler_sha256':H(compiler.read_bytes()),'native_sha256':H(binary.read_bytes()),'previous_native_sha256':H(previous.read_bytes()),'source_sha256':{n:H((src/n).read_bytes()) for n in ('tensor.dur','quantized_matvec.dur','quantized_bias.dur','quantized_two_layer.dur','quantized_two_layer_demo.dur')},'cases':sum(counts.values()),'output_scalars':values,'counts':counts,'actual_separate_stage_comparisons':cross,'authority_checks':2,'passed':True},indent=2,sort_keys=True))
if __name__=='__main__':main()
