#!/usr/bin/env python3
"""Independent sparse polynomial coefficient derivative oracle using Python ints."""
import argparse, hashlib, json, os, random, struct, subprocess, tempfile
from pathlib import Path
MIN=-(1<<63);MAX=(1<<63)-1

def H(b):return hashlib.sha256(b).hexdigest()
def err(n):return f'ERR {n}\n0\n'.encode()
def node(op,a=0,b=0,k=0):return bytes([op,a,b])+struct.pack('<q',k)
def tape(nodes):return b'DUAD1'+bytes([len(nodes)])+b''.join(nodes)
def frame(x,nodes):return b'DUAF1'+struct.pack('<q',x)+tape(nodes)
def evaluate(p,x):return sum(c*pow(x,d) for d,c in p.items())
def derivative(p):return {d-1:c*d for d,c in p.items() if d and c}
def plus(a,b,sgn=1):
    p=dict(a)
    for d,c in b.items():p[d]=p.get(d,0)+sgn*c
    return {d:c for d,c in p.items() if c}
def multiply(a,b):
    p={}
    for d,c in a.items():
        for e,f in b.items():p[d+e]=p.get(d+e,0)+c*f
    return {d:c for d,c in p.items() if c}
def checked(x):
    if not MIN<=x<=MAX:raise OverflowError
    return x
def oracle(data):
    if not 13<=len(data)<=195 or data[:5]!=b'DUAF1':return err(111)
    x=struct.unpack_from('<q',data,5)[0];t=data[13:]
    if not 17<=len(t)<=182 or t[:5]!=b'DUAD1':return err(110)
    n=t[5]
    if not 1<=n<=16 or len(t)!=6+11*n:return err(110)
    records=[]
    for i in range(n):
        p=6+11*i;op,a,b=t[p:p+3];k=struct.unpack_from('<q',t,p+3)[0]
        if op in (1,2):
            if a or b or (op==1 and k):return err(110)
        elif op in (3,4,5):
            if a>=i or b>=i or k:return err(110)
        else:return err(110)
        records.append((op,a,b,k))
    polys=[]
    try:
        for op,a,b,k in records:
            if op==1:p={1:1}
            elif op==2:p={0:k} if k else {}
            elif op==3:p=plus(polys[a],polys[b])
            elif op==4:p=plus(polys[a],polys[b],-1)
            else:
                pa,pb=polys[a],polys[b]
                # Native polynomial value must fit, and the specified two
                # product-rule intermediate terms must independently fit.
                checked(evaluate(pa,x)*evaluate(pb,x));checked(evaluate(derivative(pa),x)*evaluate(pb,x));checked(evaluate(pa,x)*evaluate(derivative(pb),x))
                p=multiply(pa,pb)
            value=checked(evaluate(p,x));grad=checked(evaluate(derivative(p),x));polys.append(p)
        return f'VALUE {value}\nDERIVATIVE {grad}\n0\n'.encode()
    except OverflowError:return err(11)
def main():
    assert __debug__
    p=argparse.ArgumentParser();p.add_argument('compiler',type=Path);p.add_argument('--source-dir',type=Path,default=Path(__file__).resolve().parents[3]/'examples/genesis/tensor');args=p.parse_args();compiler=args.compiler.resolve(strict=True);src=args.source_dir.resolve(strict=True)
    env=os.environ.copy();env.pop('DUR_STORAGE_ROOT',None);env.pop('DUR_NET_ADDR',None)
    with tempfile.TemporaryDirectory(prefix='dur-autodiff-') as td:
        root=Path(td);store=root/'store';store.mkdir();case=store/'autodiff.duaf';suffix='.exe' if os.name=='nt' else '';binary=root/('autodiff'+suffix)
        subprocess.run([compiler,'check',src/'autodiff_demo.dur'],check=True,env=env,timeout=60)
        subprocess.run([compiler,'build',src/'autodiff_demo.dur',binary],check=True,env=env,timeout=240)
        def run(e):
            c=subprocess.run([binary],check=True,capture_output=True,env=e,timeout=10);assert not c.stderr,c;return c.stdout
        assert run(env)==b'-1\n';tenv=dict(env,DUR_STORAGE_ROOT=str(store));assert run(tenv)==b'-2\n';counts={};nonzero=0
        def test(data):
            nonlocal nonzero
            expected=oracle(data);case.write_bytes(data);actual=run(tenv);assert actual==expected,(data.hex(),expected,actual);assert case.read_bytes()==data;k='value_derivative' if actual.startswith(b'VALUE') else actual.splitlines()[0].decode();counts[k]=counts.get(k,0)+1
            if k=='value_derivative' and actual.splitlines()[1]!=b'DERIVATIVE 0':nonzero+=1
        rng=random.Random(57)
        # Horner form, independently represented as coefficients by the oracle.
        for degree in range(0,7):
            for _ in range(20):
                coeff=[rng.randrange(-20,21) for _ in range(degree+1)];nodes=[node(1),node(2,k=coeff[0])];last=1
                # 3 instructions per degree, so cap to 4, extra degrees tested by repeated square.
                for c in coeff[1:5]:
                    nodes.extend([node(5,last,0),node(2,k=c),node(3,len(nodes),len(nodes)+1)]);last=len(nodes)-1
                for x in [-10,-2,-1,0,1,2,10,MAX,MIN]:test(frame(x,nodes))
        for _ in range(150):
            nodes=[]
            for i in range(rng.randrange(1,17)):
                op=rng.randrange(1,6) if i else rng.randrange(1,3)
                if op==1:nodes.append(node(1))
                elif op==2:nodes.append(node(2,k=rng.choice([rng.randrange(-100,101),MIN,MAX])))
                else:nodes.append(node(op,rng.randrange(i),rng.randrange(i)))
            for x in [-2,0,2]:test(frame(x,nodes))
        # x^2, x-x, x^0 (constant), repeated square to degree 32768, signed bounds.
        for nodes in [[node(1),node(5,0,0)],[node(1),node(4,0,0)],[node(2,k=MIN)],[node(1)]+[node(5,i-1,i-1) for i in range(1,16)],[node(2,k=MIN),node(2,k=MIN),node(4,0,1)],[node(2,k=0),node(2,k=MIN),node(4,0,1)],[node(2,k=MAX),node(1),node(5,0,1),node(2,k=2),node(5,2,3)],[node(2,k=MAX),node(1),node(5,0,1),node(5,2,1)]]:
            for x in [-2,-1,0,1,2,MAX,MIN]:test(frame(x,nodes))
        valid=frame(2,[node(1),node(2,k=3),node(5,0,1)])
        for b in [b'',b'DUAF1',bytes(196),valid+b'\x00',valid[:-1],b'NOPE!'+valid[5:],valid[:13]+b'NOPE!'+valid[18:],frame(1,[]),frame(1,[node(1)]*17),frame(1,[node(5,0,0)]),frame(1,[node(1,a=1)]),frame(1,[node(2,b=1)]),frame(1,[node(1,k=1)]),frame(1,[node(1),node(3,0,0,1)]),frame(1,[node(1),node(6)]),frame(1,[node(1),node(3,0,1)]),frame(1,[node(2,k=MAX),node(2,k=1),node(3,0,1),node(255)])]:test(b)
        print(json.dumps({'profile':'native-dur-next-exact-polynomial-autodiff','compiler_sha256':H(compiler.read_bytes()),'native_sha256':H(binary.read_bytes()),'source_sha256':{n:H((src/n).read_bytes()) for n in ('autodiff.dur','autodiff_demo.dur','tensor.dur')},'cases':sum(counts.values()),'counts':counts,'nonzero_derivative_cases':nonzero,'authority_checks':2,'passed':True},indent=2,sort_keys=True))
if __name__=='__main__':main()
