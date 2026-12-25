#!/usr/bin/env python3
"""Independent exact symbolic objective polynomial and bigint checked reference."""
import argparse, json, os, random, struct, subprocess, tempfile
from pathlib import Path
from autodiff_multi_oracle import H, err, node, tape, oracle as individual, plus, multiply, evaluate, derivative, checked, MIN, MAX

def longs(xs):return b''.join(struct.pack('<q',x) for x in xs)
def frame(params,f,features,targets,d,nodes):return b'DUAL1'+bytes([len(params),f,len(targets)])+longs(params)+longs(features)+longs(targets)+tape(d,nodes)
def polynomial(t):
    d,n=t[5:7];polys=[]
    for i in range(n):
        at=7+i*11;op,a,b=t[at:at+3];k=struct.unpack_from('<q',t,at+3)[0]
        if op==1:q={tuple(int(a==j) for j in range(d)):1}
        elif op==2:q={(0,)*d:k} if k else {}
        elif op==3:q=plus(polys[a],polys[b])
        elif op==4:q=plus(polys[a],polys[b],-1)
        else:q=multiply(polys[a],polys[b])
        polys.append(q)
    return polys[-1]
def substitute(poly,p,features):
    out={}
    for powers,c in poly.items():
        k=powers[:p]
        for x,e in zip(features,powers[p:]):c*=pow(x,e)
        out[k]=out.get(k,0)+c
    return {k:c for k,c in out.items() if c}
def oracle(data):
    if not 8<=len(data)<=455 or data[:5]!=b'DUAL1':return err(114)
    p,f,n=data[5:8]
    if not 1<=p<=4 or f>3 or p+f>4 or not 1<=n<=8:return err(113)
    a=8+8*p;b=a+8*n*f;c=b+8*n
    if len(data)<c:return err(114)
    params=struct.unpack_from(f'<{p}q',data,8);features=struct.unpack_from(f'<{n*f}q',data,a);targets=struct.unpack_from(f'<{n}q',data,b);t=data[c:]
    loss=0;grad=[0]*p;objective={}
    try:
        for i in range(n):
            row=features[i*f:(i+1)*f];x=params+row
            res=individual(b'DUAX1'+bytes([len(x)])+longs(x)+t)
            if res.startswith(b'ERR '):return res
            val=int(res.splitlines()[0].split()[1]);g=list(map(int,res.splitlines()[2:-1]));residual=checked(val-targets[i]);square=checked(residual*residual);loss=checked(loss+square);factor=checked(2*residual)
            for k in range(p):grad[k]=checked(grad[k]+checked(factor*g[k]))
            # Independently construct exact objective polynomial after specializing
            # fixed feature coordinates and target, then differentiate coefficients.
            q=plus(substitute(polynomial(t),p,row),{(0,)*p:targets[i]},-1);objective=plus(objective,multiply(q,q))
        assert evaluate(objective,params)==loss
        assert [evaluate(derivative(objective,k),params) for k in range(p)]==grad
        return (f'LOSS {loss}\nGRADIENT {p}\n'+'\n'.join(map(str,grad))+'\n0\n').encode()
    except OverflowError:return err(11)
def main():
    assert __debug__
    p=argparse.ArgumentParser();p.add_argument('compiler',type=Path);p.add_argument('--source-dir',type=Path,default=Path(__file__).resolve().parents[3]/'examples/genesis/tensor');args=p.parse_args();compiler=args.compiler.resolve(strict=True);src=args.source_dir.resolve(strict=True)
    env=os.environ.copy();env.pop('DUR_STORAGE_ROOT',None);env.pop('DUR_NET_ADDR',None)
    with tempfile.TemporaryDirectory(prefix='dur-polynomial-loss-') as td:
        root=Path(td);store=root/'store';store.mkdir();case=store/'loss.dual';suffix='.exe' if os.name=='nt' else '';binary=root/('loss'+suffix)
        subprocess.run([compiler,'check',src/'polynomial_loss_demo.dur'],check=True,env=env,timeout=60)
        subprocess.run([compiler,'build',src/'polynomial_loss_demo.dur',binary],check=True,env=env,timeout=240)
        def run(e):
            c=subprocess.run([binary],check=True,capture_output=True,env=e,timeout=10);assert not c.stderr,c;return c.stdout
        assert run(env)==b'-1\n';tenv=dict(env,DUR_STORAGE_ROOT=str(store));assert run(tenv)==b'-2\n';counts={};zeros=nonzeros=components=0
        def test(data):
            nonlocal zeros,nonzeros,components
            expected=oracle(data);case.write_bytes(data);actual=run(tenv);assert actual==expected,(data.hex(),expected,actual);assert case.read_bytes()==data;k='loss_gradient' if actual.startswith(b'LOSS') else actual.splitlines()[0].decode();counts[k]=counts.get(k,0)+1
            if k=='loss_gradient':
                g=list(map(int,actual.splitlines()[2:-1]));components+=len(g);zeros+=sum(v==0 for v in g);nonzeros+=sum(v!=0 for v in g)
        rng=random.Random(59)
        for p in range(1,5):
            for f in range(5-p):
                d=p+f
                for n in range(1,9):
                    for _ in range(16):
                        nodes=[]
                        for i in range(rng.randrange(1,13)):
                            op=rng.randrange(1,6) if i else rng.randrange(1,3)
                            if op==1:nodes.append(node(1,rng.randrange(d)))
                            elif op==2:nodes.append(node(2,k=rng.randrange(-20,21)))
                            else:nodes.append(node(op,rng.randrange(i),rng.randrange(i)))
                        params=[rng.randrange(-5,6) for _ in range(p)];features=[rng.randrange(-5,6) for _ in range(n*f)];targets=[rng.randrange(-15,16) for _ in range(n)]
                        test(frame(params,f,features,targets,d,nodes))
        # Shared parameter w and row feature x: w*x, including perfect and canceled gradient.
        linear=[node(1,0),node(1,1),node(5,0,1)]
        for targets in [[2,4,6],[1,3,7],[0,0,0]]:test(frame([2],1,[1,2,3],targets,2,linear))
        # Signed boundary failures: residual, square, aggregate loss, chain term, gradient sum.
        for params,f,features,targets,d,nodes in [([MAX],0,[],[-1],1,[node(1)]),([MIN],0,[],[1],1,[node(1)]),([3037000500],0,[],[0],1,[node(1)]),([3037000499],0,[],[0,0],1,[node(1)]),([0],1,[MAX],[1],2,linear),([0],1,[MAX//4,MAX//4],[1,1],2,linear),([1],1,[MAX],[0],2,linear)]:test(frame(params,f,features,targets,d,nodes))
        valid=frame([2],1,[3],[6],2,linear)
        for b in [b'',b'DUAL1',bytes(456),valid+b'\x00',valid[:-1],b'NOPE!'+valid[5:],valid[:5]+bytes([0])+valid[6:],valid[:5]+bytes([5])+valid[6:],valid[:6]+bytes([4])+valid[7:],valid[:7]+bytes([0])+valid[8:],valid[:7]+bytes([9])+valid[8:],valid[:8],frame([1],0,[],[0],2,[node(1,0)]),frame([1],0,[],[0],1,[node(5,0,0)]),frame([1],0,[],[0],1,[])]:test(b)
        print(json.dumps({'profile':'native-dur-next-polynomial-squared-loss','compiler_sha256':H(compiler.read_bytes()),'native_sha256':H(binary.read_bytes()),'source_sha256':{n:H((src/n).read_bytes()) for n in ('autodiff_multi.dur','polynomial_loss.dur','polynomial_loss_demo.dur','tensor.dur')},'cases':sum(counts.values()),'counts':counts,'gradient_components':components,'zero_components':zeros,'nonzero_components':nonzeros,'authority_checks':2,'passed':True},indent=2,sort_keys=True))
if __name__=='__main__':main()
