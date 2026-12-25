#!/usr/bin/env python3
"""Independent Python bigint batch reference and actual prior native rows."""
import argparse, json, os, random, struct, subprocess, tempfile
from pathlib import Path
from quantized_model_oracle import H, err, encode, request, oracle as scalar_oracle, MIN, MAX

def batch_request(pin,count,inputs):return b'DURI2'+pin+bytes([count])+inputs
def oracle(b,r):
    if not 38<=len(r)<=1062 or r[:5]!=b'DURI2':return err(104)
    if not 60<=len(b)<=1578:return err(102)
    if H(b)!=r[5:37]:return err(103)
    if b[:5]!=b'DURQ1':return err(102)
    m,flag,ni,nh,no=b[5:10]
    if not 1<=m<=4 or flag>1:return err(102)
    if not 1<=ni<=64 or not 1<=nh<=16 or not 1<=no<=16:return err(100)
    count=r[37];inputs=r[38:]
    if not 1<=count<=16 or len(inputs)!=count*ni:return err(105)
    if len(b)!=42+ni*nh+nh*no+8*nh+8*no:return err(100)
    result=bytearray(b'DURB1'+bytes([m,count,no]))
    for i in range(count):
        expected=scalar_oracle(b,request(H(b),inputs[i*ni:(i+1)*ni]))
        if expected.startswith(b'ERR '):return expected
        encoded=bytes.fromhex(expected.splitlines()[0][7:].decode());assert encoded[:7]==b'DURR1'+bytes([m,no]);result.extend(encoded[7:])
    return b'BATCH '+bytes(result).hex().encode()+b'\n0\n'
def flip(x,i):return x[:i]+bytes([x[i]^1])+x[i+1:]
def main():
    assert __debug__
    p=argparse.ArgumentParser();p.add_argument('compiler',type=Path);p.add_argument('--source-dir',type=Path,default=Path(__file__).resolve().parents[3]/'examples/genesis/tensor');args=p.parse_args();compiler=args.compiler.resolve(strict=True);src=args.source_dir.resolve(strict=True)
    env=os.environ.copy();env.pop('DUR_STORAGE_ROOT',None);env.pop('DUR_NET_ADDR',None)
    with tempfile.TemporaryDirectory(prefix='dur-int8-batch-') as td:
        root=Path(td);store=root/'store';store.mkdir();model=store/'model.durq';rq=store/'request.durb';scalar=store/'request.duri';suffix='.exe' if os.name=='nt' else '';binary=root/('batch'+suffix);previous=root/('previous'+suffix)
        for name,out in [('quantized_batch_demo.dur',binary),('quantized_model_demo.dur',previous)]:
            subprocess.run([compiler,'check',src/name],check=True,env=env,timeout=60)
            subprocess.run([compiler,'build',src/name,out],check=True,env=env,timeout=240)
        def run(binary,e):
            c=subprocess.run([binary],check=True,capture_output=True,env=e,timeout=10);assert not c.stderr,c;return c.stdout
        assert run(binary,env)==b'-1\n';tenv=dict(env,DUR_STORAGE_ROOT=str(store));assert run(binary,tenv)==b'-2\n';model.write_bytes(b'');assert run(binary,tenv)==b'-3\n';counts={};values=0;native_rows=0
        def test(b,r,cross=False):
            nonlocal values,native_rows
            expected=oracle(b,r);model.write_bytes(b);rq.write_bytes(r);actual=run(binary,tenv);assert actual==expected,(b.hex(),r.hex(),expected,actual);assert model.read_bytes()==b and rq.read_bytes()==r;k={1:'i64',2:'relu_i64',3:'int8',4:'relu_int8'}[b[5]] if actual.startswith(b'BATCH') else actual.splitlines()[0].decode();counts[k]=counts.get(k,0)+1
            if actual.startswith(b'BATCH'):values+=b[9]*r[37]
            if cross:
                rows=[];ni=b[7];count=r[37];inputs=r[38:];fail=None
                for i in range(count):
                    req=request(r[5:37],inputs[i*ni:(i+1)*ni]);scalar.write_bytes(req);single=run(previous,tenv);assert scalar.read_bytes()==req and model.read_bytes()==b;assert single==scalar_oracle(b,req);native_rows+=1
                    if single.startswith(b'ERR '):fail=single;break
                    item=bytes.fromhex(single.splitlines()[0][7:].decode());assert item[:7]==b'DURR1'+bytes([b[5],b[9]]);rows.append(item[7:])
                combined=fail if fail is not None else b'BATCH '+(b'DURB1'+bytes([b[5],count,b[9]])+b''.join(rows)).hex().encode()+b'\n0\n';assert combined==actual
        rng=random.Random(56)
        for ni,nh,no in [(1,1,1),(2,3,7),(7,1,16),(16,16,1),(63,7,3),(64,16,16)]:
            w1=rng.randbytes(ni*nh);w2=rng.randbytes(nh*no);b1=[rng.randrange(-300,301) for _ in range(nh)];b2=[rng.randrange(-300,301) for _ in range(no)]
            for m in range(1,5):
                for flag in [0,1]:
                    b=encode(m,flag,ni,nh,no,3,7,5,9,w1,w2,b1,b2);pin=H(b)
                    for count in range(1,17):
                        inputs=rng.randbytes(ni*count);test(b,batch_request(pin,count,inputs),cross=count in (1,4,16))
                    test(flip(b,42),batch_request(pin,1,rng.randbytes(ni)))
        # Same input repeats and ordered permutations; first/middle/last overflow.
        for m in range(1,5):
            b=encode(m,0,1,1,1,1,1,1,1,b'\x01',b'\x01',[0],[0]);pin=H(b)
            test(b,batch_request(pin,4,b'\x80\xff\x00\x7f'),True);test(b,batch_request(pin,4,b'\x7f\x00\xff\x80'),True);test(b,batch_request(pin,16,bytes([7])*16),True)
            for layer in [1,2]:
                b=encode(m,0,1,1,1,1,1,1,1,b'\x01',b'\x01',[MAX if layer==1 else 0],[MAX if layer==2 else 0]);pin=H(b)
                for pos in [0,1,3]:
                    x=bytearray(4);x[pos]=1;test(b,batch_request(pin,4,bytes(x)),True)
        b=encode(1,0,1,1,1,1,1,1,1,b'\x01',b'\x01',[0],[0]);r=batch_request(H(b),1,b'\x01')
        for bad in [b'',b'DURI2',bytes(1063),b'NOPE!'+r[5:],r+b'\x01',r[:-1],flip(r,5),batch_request(H(b),0,b''),batch_request(H(b),17,bytes(17)),batch_request(H(b),16,bytes(15))]:test(b,bad)
        for bad in [b'',bytes(1579),b+b'\x00',b[:-1],b'NOPE!'+b[5:],b[:5]+b'\x00'+b[6:],b[:6]+b'\x02'+b[7:],b[:7]+b'\x00'+b[8:],b[:8]+b'\x11'+b[9:],b[:9]+b'\x00'+b[10:]]:test(bad,batch_request(H(bad),1,b'\x01'))
        for n1,d1,n2,d2 in [(-1,1,1,1),(1,0,1,1),(1,1,-1,1),(1,1,1,0)]:
            b=encode(1,0,1,1,1,n1,d1,n2,d2,b'\x01',b'\x01',[0],[0]);test(b,batch_request(H(b),1,b'\x01'),True)
        print(json.dumps({'profile':'native-dur-next-durq1-batch','compiler_sha256':H(compiler.read_bytes()).hex(),'native_sha256':H(binary.read_bytes()).hex(),'prior_single_native_sha256':H(previous.read_bytes()).hex(),'source_sha256':{n:H((src/n).read_bytes()).hex() for n in ('quantized_batch.dur','quantized_batch_demo.dur','quantized_model.dur','quantized_two_layer.dur')},'cases':sum(counts.values()),'output_scalars':values,'counts':counts,'actual_separate_native_rows':native_rows,'authority_checks':3,'passed':True},indent=2,sort_keys=True))
if __name__=='__main__':main()
