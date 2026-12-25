#!/usr/bin/env python3
"""Independent Python deque reference and canonical ring-wire checks."""
import argparse, hashlib, json, os, random, struct, subprocess, tempfile
from collections import deque
from pathlib import Path
MIN=-(1<<63);MAX=(1<<63)-1

def H(b):return hashlib.sha256(b).hexdigest()
def err(n):return f'ERR {n}\n0\n'.encode()
def le(n):return struct.pack('<q',n)
def frame(mode,arg=0,wire=b''):return b'DQF1'+bytes([mode])+le(arg)+wire
def encode(cap,head,logical):
    slots=[0]*cap
    for i,value in enumerate(logical):slots[(head+i)%cap]=value
    return b'DQR1'+bytes([cap,head,len(logical)])+b''.join(map(le,slots))
def decode(w):
    if not 15<=len(w)<=135 or w[:4]!=b'DQR1':raise ValueError
    cap,head,n=w[4:7]
    if not 1<=cap<=16 or head>=cap or n>cap or len(w)!=7+8*cap or (n==0 and head!=0):raise ValueError
    physical=struct.unpack_from(f'<{cap}q',w,7);order=physical[head:]+physical[:head]
    if any(order[n:]):raise ValueError
    return cap,head,deque(order[:n])
def oracle(b):
    if not 13<=len(b)<=148 or b[:4]!=b'DQF1':return err(124)
    m=b[4];arg=struct.unpack_from('<q',b,5)[0];wire=b[13:]
    if m==1:
        if wire:return err(124)
        if not 1<=arg<=16:return err(121)
        return b'QUEUE '+encode(arg,0,[]).hex().encode()+b'\n0\n'
    if m not in (2,3,4,5) or (m!=2 and arg):return err(124)
    try:cap,head,q=decode(wire)
    except ValueError:return err(120)
    if m==2:
        if len(q)==cap:return err(122)
        q.append(arg);return b'QUEUE '+encode(cap,head,q).hex().encode()+b'\n0\n'
    if m==5:return f'LENGTH {len(q)}\n0\n'.encode()
    if not q:return err(123)
    if m==4:return f'FRONT {q[0]}\n0\n'.encode()
    value=q.popleft();new_head=(head+1)%cap if q else 0
    return b'POP '+(b'DQP1'+le(value)+encode(cap,new_head,q)).hex().encode()+b'\n0\n'
def flip(x,i):return x[:i]+bytes([x[i]^1])+x[i+1:]
def main():
    assert __debug__
    p=argparse.ArgumentParser();p.add_argument('compiler',type=Path);p.add_argument('--source-dir',type=Path,default=Path(__file__).resolve().parents[3]/'examples/genesis/collections');args=p.parse_args();compiler=args.compiler.resolve(strict=True);src=args.source_dir.resolve(strict=True)
    env=os.environ.copy();env.pop('DUR_STORAGE_ROOT',None);env.pop('DUR_NET_ADDR',None)
    with tempfile.TemporaryDirectory(prefix='dur-ring-') as td:
        root=Path(td);store=root/'store';store.mkdir();case=store/'queue.dqf';suffix='.exe' if os.name=='nt' else '';binary=root/('queue'+suffix)
        subprocess.run([compiler,'check',src/'ring_queue_demo.dur'],check=True,env=env,timeout=60)
        subprocess.run([compiler,'build',src/'ring_queue_demo.dur',binary],check=True,env=env,timeout=240)
        def run(e):
            c=subprocess.run([binary],check=True,capture_output=True,env=e,timeout=10);assert not c.stderr,c;return c.stdout
        assert run(env)==b'-1\n';tenv=dict(env,DUR_STORAGE_ROOT=str(store));assert run(tenv)==b'-2\n';counts={};replay=wrap=0
        def test(data):
            expected=oracle(data);case.write_bytes(data);actual=run(tenv);assert actual==expected,(data.hex(),expected,actual);assert case.read_bytes()==data;k=actual.splitlines()[0].decode() if actual.startswith(b'ERR') else actual.split(b' ',1)[0].decode();counts[k]=counts.get(k,0)+1;return actual
        def payload(out):return bytes.fromhex(out.splitlines()[0].split(b' ',1)[1].decode())
        rng=random.Random(60)
        for cap in range(1,17):
            # Every possible valid physical head/count combination, including wrap.
            for n in range(cap+1):
                for head in range(cap) if n else [0]:
                    logical=[rng.choice([MIN,MAX,0,-1,rng.randrange(-1000,1001)]) for _ in range(n)];w=encode(cap,head,logical)
                    for m,arg in [(2,rng.randrange(-1000,1001)),(3,0),(4,0),(5,0)]:test(frame(m,arg,w))
                    if n<cap:
                        unused=(head+n)%cap;test(frame(5,0,flip(w,7+8*unused)))
            w=payload(test(frame(1,cap)));q=deque()
            # Repeated actual native fill, partial drain, refill cycles force wraparound.
            for cycle in range(6):
                while len(q)<cap:
                    v=rng.choice([MIN,MAX,0,rng.randrange(-1000,1001)]);prev=w;w=payload(test(frame(2,v,w)));q.append(v);assert decode(w)[2]==q;replay+=1
                    if (decode(prev)[1]+len(q)-1)%cap==0 and decode(prev)[1]!=0:wrap+=1
                test(frame(2,0,w));drain=max(1,cap//2)
                for _ in range(drain):
                    test(frame(4,0,w));prev=w;pop=payload(test(frame(3,0,w)));assert pop[:4]==b'DQP1';assert struct.unpack_from('<q',pop,4)[0]==q.popleft();w=pop[12:];assert decode(w)[2]==q;replay+=1
                    if decode(prev)[1]==cap-1 and q:wrap+=1
            while q:
                pop=payload(test(frame(3,0,w)));assert struct.unpack_from('<q',pop,4)[0]==q.popleft();w=pop[12:];replay+=1
            assert w==encode(cap,0,[]);test(frame(3,0,w));test(frame(4,0,w))
        for cap in [MIN,-1,0,17,MAX]:test(frame(1,cap))
        for b in [b'',b'DQF1',bytes(149),b'NOPE'+bytes(9),frame(1,1,b'\0'),frame(4,1,encode(1,0,[])),frame(6,0,encode(1,0,[])),frame(3,0,b''),frame(5,0,b'NOPE'+bytes(11)),frame(5,0,b'DQR1'+bytes([0,0,0])+bytes(8)),frame(5,0,b'DQR1'+bytes([1,1,0])+bytes(8)),frame(5,0,b'DQR1'+bytes([2,1,0])+bytes(16)),frame(5,0,b'DQR1'+bytes([1,0,2])+bytes(8)),frame(5,0,encode(1,0,[])+b'\x00')]:test(b)
        print(json.dumps({'profile':'native-dur-next-bounded-ring-queue','compiler_sha256':H(compiler.read_bytes()),'native_sha256':H(binary.read_bytes()),'source_sha256':{n:H((src/n).read_bytes()) for n in ('ring_queue.dur','ring_queue_demo.dur')},'cases':sum(counts.values()),'counts':counts,'actual_replayed_updates':replay,'observed_wrap_events':wrap,'authority_checks':2,'passed':True},indent=2,sort_keys=True))
if __name__=='__main__':main()
