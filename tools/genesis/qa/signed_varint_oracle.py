#!/usr/bin/env python3
"""Independent Python bigint canonical signed LEB128 and ZigZag reference."""
import argparse, hashlib, json, os, random, struct, subprocess, tempfile
from pathlib import Path
MIN=-(1<<63);MAX=(1<<63)-1;UMAX=(1<<64)-1

def H(b):return hashlib.sha256(b).hexdigest()
def err(n):return f'ERR {n}\n0\n'.encode()
def ints(v):return struct.pack('<q',v)
def frame(m,p):return b'DSV1'+bytes([m])+p
def sleb(v):
    n=next(n for n in range(1,11) if -(1<<(7*n-1))<=v<(1<<(7*n-1)))
    encoded=v%(1<<(7*n));return bytes(((encoded>>(7*i))&127)|(128 if i<n-1 else 0) for i in range(n))
def uleb(v):
    n=max(1,(v.bit_length()+6)//7);return bytes(((v>>(7*i))&127)|(128 if i<n-1 else 0) for i in range(n))
def zigzag(v):return uleb(2*v if v>=0 else -2*v-1)
def oracle(data):
    if not 5<=len(data)<=16 or data[:4]!=b'DSV1':return err(182)
    m=data[4];p=data[5:]
    if m in (1,3):
        if len(p)!=8:return err(182)
        v=struct.unpack('<q',p)[0];return b'ENCODED '+(sleb(v) if m==1 else zigzag(v)).hex().encode()+b'\n0\n'
    if m not in (2,4):return err(182)
    if not 1<=len(p)<=10 or any(x<128 for x in p[:-1]) or p[-1]>=128:return err(180)
    raw=sum((b&127)<<(7*i) for i,b in enumerate(p))
    if m==2:
        v=raw-(1<<(7*len(p))) if p[-1]&64 else raw
        if not MIN<=v<=MAX:return err(181)
        if sleb(v)!=p:return err(180)
    else:
        if raw>UMAX:return err(181)
        v=raw//2 if raw%2==0 else -(raw//2)-1
        if zigzag(v)!=p:return err(180)
    return f'VALUE {v}\n0\n'.encode()
def main():
    assert __debug__
    p=argparse.ArgumentParser();p.add_argument('compiler',type=Path);p.add_argument('--source-dir',type=Path,default=Path(__file__).resolve().parents[3]/'examples/genesis/serialization');args=p.parse_args();compiler=args.compiler.resolve(strict=True);src=args.source_dir.resolve(strict=True)
    env=os.environ.copy();env.pop('DUR_STORAGE_ROOT',None);env.pop('DUR_NET_ADDR',None)
    with tempfile.TemporaryDirectory(prefix='dur-signed-varint-') as td:
        root=Path(td);store=root/'store';store.mkdir();case=store/'varint.dsv';suffix='.exe' if os.name=='nt' else '';binary=root/('varint'+suffix)
        subprocess.run([compiler,'check',src/'signed_varint_demo.dur'],check=True,env=env,timeout=60)
        subprocess.run([compiler,'build',src/'signed_varint_demo.dur',binary],check=True,env=env,timeout=240)
        def run(e):
            c=subprocess.run([binary],capture_output=True,env=e,timeout=10);assert c.returncode==0 and not c.stderr,c;return c.stdout
        assert run(env)==b'-1\n';tenv=dict(env,DUR_STORAGE_ROOT=str(store));assert run(tenv)==b'-2\n';counts={};roundtrips=0
        def test(data):
            expected=oracle(data);case.write_bytes(data);actual=run(tenv);assert actual==expected,(data.hex(),expected,actual);assert case.read_bytes()==data;k=actual.splitlines()[0].decode() if actual.startswith(b'ERR') else ('SLEB_' if data[4]<=2 else 'ZIGZAG_')+actual.split(b' ',1)[0].decode();counts[k]=counts.get(k,0)+1;return actual
        def payload(out):return bytes.fromhex(out.splitlines()[0].split(b' ',1)[1].decode())
        def roundtrip(v):
            nonlocal roundtrips
            for enc,dec in [(1,2),(3,4)]:
                out=payload(test(frame(enc,ints(v))));assert int(test(frame(dec,out)).splitlines()[0][6:])==v;roundtrips+=1
        known=[(0,b'\0',b'\0'),(-1,b'\x7f',b'\1'),(1,b'\1',b'\2'),(63,b'?',b'~'),(64,b'\xc0\0',b'\x80\1'),(-64,b'@',b'\x7f'),(-65,b'\xbf\x7f',b'\x81\1'),(MIN,b'\x80'*9+b'\x7f',b'\xff'*9+b'\1'),(MAX,b'\xff'*9+b'\0',b'\xfe'+b'\xff'*8+b'\1')]
        for v,s,z in known:assert sleb(v)==s and zigzag(v)==z;roundtrip(v)
        rng=random.Random(70)
        vals=set(range(-150,151))|{MIN,MIN+1,MAX-1,MAX}
        for exponent in range(64):
            for sign in (-1,1):
                for delta in (-2,-1,0,1,2):
                    v=sign*(1<<exponent)+delta
                    if MIN<=v<=MAX:vals.add(v)
        for _ in range(500):vals.add(rng.randrange(MIN,MAX+1))
        for v in sorted(vals):roundtrip(v)
        for v in [-150,-65,-64,-1,0,1,64,127,128,MAX,MIN]:
            for m,encoded in [(2,sleb(v)),(4,zigzag(v))]:
                test(frame(m,encoded[:-1]));test(frame(m,encoded+b'\0'))
                if len(encoded)<10:
                    extension=127 if m==2 and v<0 else 0;test(frame(m,encoded[:-1]+bytes([encoded[-1]|128,extension])))
        for final in range(128):
            for first in [b'\x80'*9,b'\xff'*9]:
                test(frame(2,first+bytes([final])));test(frame(4,first+bytes([final])))
        for _ in range(400):
            b=rng.randbytes(rng.randrange(12));test(frame(2,b));test(frame(4,b))
        for bad in [b'',b'DSV1',b'NOPE\x01',bytes(17),frame(5,b''),frame(1,b'\0'),frame(3,b'\0'*9)]:test(bad)
        print(json.dumps({'profile':'native-dur-next-canonical-signed-varint','compiler_sha256':H(compiler.read_bytes()),'native_sha256':H(binary.read_bytes()),'source_sha256':{n:H((src/n).read_bytes()) for n in ('signed_varint.dur','signed_varint_demo.dur')},'cases':sum(counts.values()),'counts':counts,'actual_roundtrips':roundtrips,'authority_checks':2,'passed':True},indent=2,sort_keys=True))
if __name__=='__main__':main()
