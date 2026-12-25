#!/usr/bin/env python3
"""Independent sparse multivariate polynomial coefficient/partial derivative oracle."""
import argparse, hashlib, json, os, random, struct, subprocess, tempfile
from pathlib import Path
MIN=-(1<<63);MAX=(1<<63)-1

def H(b):return hashlib.sha256(b).hexdigest()
def err(n):return f'ERR {n}\n0\n'.encode()
def node(op,a=0,b=0,k=0):return bytes([op,a,b])+struct.pack('<q',k)
def tape(d,nodes):return b'DUAG1'+bytes([d,len(nodes)])+b''.join(nodes)
def frame(x,d,nodes):return b'DUAX1'+bytes([len(x)])+b''.join(struct.pack('<q',v) for v in x)+tape(d,nodes)
def evaluate(p,x):
    out=0
    for powers,c in p.items():
        term=c
        for index,e in enumerate(powers):term*=pow(x[index],e)
        out+=term
    return out

def derivative(p,k):
    out={}
    for powers,c in p.items():
        if powers[k]:
            v=list(powers);v[k]-=1;out[tuple(v)]=c*powers[k]
    return out

def plus(a,b,sgn=1):
    p=dict(a)
    for d,c in b.items():p[d]=p.get(d,0)+sgn*c
    return {d:c for d,c in p.items() if c}
def multiply(a,b):
    p={}
    for d,c in a.items():
        for e,f in b.items():
            z=tuple(x+y for x,y in zip(d,e));p[z]=p.get(z,0)+c*f
    return {d:c for d,c in p.items() if c}
def checked(x):
    if not MIN<=x<=MAX:raise OverflowError
    return x
def oracle(data):
    if not 6<=len(data)<=221 or data[:5]!=b'DUAX1':return err(111)
    nx=data[5]
    if not 1<=nx<=4 or len(data)<6+8*nx:return err(111)
    x=struct.unpack_from(f'<{nx}q',data,6);t=data[6+8*nx:]
    if not 18<=len(t)<=183 or t[:5]!=b'DUAG1':return err(110)
    d,n=t[5:7]
    if not 1<=d<=4 or not 1<=n<=16 or len(t)!=7+11*n:return err(110)
    records=[]
    for i in range(n):
        p=7+11*i;op,a,b=t[p:p+3];k=struct.unpack_from('<q',t,p+3)[0]
        if op==1:
            if a>=d or b or k:return err(110)
        elif op==2:
            if a or b:return err(110)
        elif op in (3,4,5):
            if a>=i or b>=i or k:return err(110)
        else:return err(110)
        records.append((op,a,b,k))
    if nx!=d:return err(112)
    polys=[]
    try:
        for op,a,b,k in records:
            if op==1:p={tuple(int(a==j) for j in range(d)):1}
            elif op==2:p={(0,)*d:k} if k else {}
            elif op==3:p=plus(polys[a],polys[b])
            elif op==4:p=plus(polys[a],polys[b],-1)
            else:
                pa,pb=polys[a],polys[b];av=evaluate(pa,x);bv=evaluate(pb,x);checked(av*bv)
                for j in range(d):
                    checked(evaluate(derivative(pa,j),x)*bv);checked(av*evaluate(derivative(pb,j),x))
                p=multiply(pa,pb)
            value=checked(evaluate(p,x));g=[checked(evaluate(derivative(p,j),x)) for j in range(d)];polys.append(p)
        return (f'VALUE {value}\nGRADIENT {d}\n'+'\n'.join(map(str,g))+'\n0\n').encode()
    except OverflowError:return err(11)
def main():
    assert __debug__
    p=argparse.ArgumentParser();p.add_argument('compiler',type=Path);p.add_argument('--source-dir',type=Path,default=Path(__file__).resolve().parents[3]/'examples/genesis/tensor');args=p.parse_args();compiler=args.compiler.resolve(strict=True);src=args.source_dir.resolve(strict=True)
    env=os.environ.copy();env.pop('DUR_STORAGE_ROOT',None);env.pop('DUR_NET_ADDR',None)
    with tempfile.TemporaryDirectory(prefix='dur-autodiff-multi-') as td:
        root=Path(td);store=root/'store';store.mkdir();case=store/'autodiff.duax';suffix='.exe' if os.name=='nt' else '';binary=root/('autodiff'+suffix)
        subprocess.run([compiler,'check',src/'autodiff_multi_demo.dur'],check=True,env=env,timeout=60)
        subprocess.run([compiler,'build',src/'autodiff_multi_demo.dur',binary],check=True,env=env,timeout=240)
        def run(e):
            c=subprocess.run([binary],check=True,capture_output=True,env=e,timeout=10);assert not c.stderr,c;return c.stdout
        assert run(env)==b'-1\n';tenv=dict(env,DUR_STORAGE_ROOT=str(store));assert run(tenv)==b'-2\n';counts={};zeros=nonzeros=components=0
        def test(data):
            nonlocal zeros,nonzeros,components
            expected=oracle(data);case.write_bytes(data);actual=run(tenv);assert actual==expected,(data.hex(),expected,actual);assert case.read_bytes()==data;k='value_gradient' if actual.startswith(b'VALUE') else actual.splitlines()[0].decode();counts[k]=counts.get(k,0)+1
            if k=='value_gradient':
                g=list(map(int,actual.splitlines()[2:-1]));components+=len(g);zeros+=sum(v==0 for v in g);nonzeros+=sum(v!=0 for v in g)
        rng=random.Random(58)
        for d in range(1,5):
            for i in range(d):
                for j in range(d):
                    # Duplicate variable references deliberately use separate input nodes.
                    for op in [3,4,5]:
                        nodes=[node(1,i),node(1,j),node(op,0,1)]
                        for x in [[0]*d,[1]*d,[-2]*d,[MAX]*d,[MIN]*d,list(range(d))]:test(frame(x,d,nodes))
            for _ in range(180):
                nodes=[]
                for i in range(rng.randrange(1,17)):
                    op=rng.randrange(1,6) if i else rng.randrange(1,3)
                    if op==1:nodes.append(node(1,rng.randrange(d)))
                    elif op==2:nodes.append(node(2,k=rng.choice([rng.randrange(-100,101),MIN,MAX])))
                    else:nodes.append(node(op,rng.randrange(i),rng.randrange(i)))
                for x in [[rng.randrange(-3,4) for _ in range(d)],[0]*d]:test(frame(x,d,nodes))
            # Product of shared dependencies with cancellation, extreme coefficient/gradient.
            for nodes in [[node(1,0)]+[node(5,i-1,i-1) for i in range(1,16)],[node(2,k=MAX),node(1,d-1),node(5,0,1),node(5,2,1)],[node(2,k=MIN),node(2,k=MIN),node(4,0,1)],[node(1,d-1),node(1,d-1),node(4,0,1)]]:
                for x in [[0]*d,[1]*d,[-2]*d]:test(frame(x,d,nodes))
        valid=frame([2,3],2,[node(1,0),node(1,1),node(5,0,1)])
        for b in [b'',b'DUAX1',bytes(222),valid+b'\x00',valid[:-1],b'NOPE!'+valid[5:],valid[:5]+b'\x00'+valid[6:],valid[:5]+b'\x05'+valid[6:],frame([1],2,[node(1,0)]),frame([1,2],1,[node(1,0)]),frame([1],0,[node(1,0)]),frame([1],5,[node(1,0)]),frame([1],1,[]),frame([1],1,[node(1)]*17),frame([1],1,[node(1,1)]),frame([1],1,[node(1,0,1)]),frame([1],1,[node(1,k=1)]),frame([1],1,[node(2,a=1)]),frame([1],1,[node(5,0,0)]),frame([1],1,[node(1),node(3,0,1)]),frame([1],1,[node(1),node(3,0,0,1)]),frame([1],1,[node(1),node(6)]),frame([1],1,[node(2,k=MAX),node(2,k=1),node(3,0,1),node(255)])]:test(b)
        print(json.dumps({'profile':'native-dur-next-multivariate-polynomial-autodiff','compiler_sha256':H(compiler.read_bytes()),'native_sha256':H(binary.read_bytes()),'source_sha256':{n:H((src/n).read_bytes()) for n in ('autodiff_multi.dur','autodiff_multi_demo.dur','tensor.dur')},'cases':sum(counts.values()),'counts':counts,'gradient_components':components,'zero_components':zeros,'nonzero_components':nonzeros,'authority_checks':2,'passed':True},indent=2,sort_keys=True))
if __name__=='__main__':main()
