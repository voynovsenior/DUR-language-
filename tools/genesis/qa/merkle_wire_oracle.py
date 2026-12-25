#!/usr/bin/env python3
"""Independent canonical DMP1 encoder/reference and native roundtrip checks."""
import argparse, hashlib, json, os, random, struct, subprocess, tempfile
from pathlib import Path

def H(b):return hashlib.sha256(b).digest()
def le(n):return struct.pack('<q',n)
def reference(cs,i):
    n=len(cs);level=[H(b'DUR-MERKLE-LEAF-V1'+le(n)+le(j)+cs[j]) if j<n else H(b'DUR-MERKLE-PAD-V1'+le(n)+le(j)) for j in range(16)]
    siblings=b'';pos=i
    while len(level)>1:
        siblings+=level[pos^1];pos//=2;level=[H(b'DUR-MERKLE-NODE-V1'+level[j]+level[j+1]) for j in range(0,len(level),2)]
    return b'DMP1'+le(n)+le(i)+cs[i]+siblings,level[0]
def frame(m,n,i,p):return b'DMW1'+bytes([m])+le(n)+le(i)+p
def result(prefix,value=b''):return prefix+value+b'\n0\n'
def flip(x,i):return x[:i]+bytes([x[i]^1])+x[i+1:]
def main():
    assert __debug__
    p=argparse.ArgumentParser();p.add_argument('compiler',type=Path);p.add_argument('--source-dir',type=Path,default=Path(__file__).resolve().parents[3]/'examples/genesis/merkle_sdk');args=p.parse_args();compiler=args.compiler.resolve(strict=True);src=args.source_dir.resolve(strict=True)
    env=os.environ.copy();env.pop('DUR_STORAGE_ROOT',None);env.pop('DUR_NET_ADDR',None)
    with tempfile.TemporaryDirectory(prefix='dur-dmp1-') as td:
        root=Path(td);store=root/'store';store.mkdir();case=store/'merkle.dmw';bin=root/('wire.exe' if os.name=='nt' else 'wire')
        subprocess.run([compiler,'check',src/'wire_demo.dur'],check=True,env=env,timeout=60)
        subprocess.run([compiler,'build',src/'wire_demo.dur',bin],check=True,env=env,timeout=240)
        def run(e):
            c=subprocess.run([bin],check=True,capture_output=True,env=e,timeout=10);assert not c.stderr,c;return c.stdout
        assert run(env)==b'-1\n';tenv=dict(env,DUR_STORAGE_ROOT=str(store));assert run(tenv)==b'-2\n';counts={}
        def test(data,expected,kind):
            case.write_bytes(data);actual=run(tenv);assert actual==expected,(kind,data.hex(),expected,actual);assert case.read_bytes()==data;counts[kind]=counts.get(kind,0)+1;return actual
        def err(data,n):test(data,result(b'ERR ',str(n).encode()),'malformed')
        rng=random.Random(50)
        for n in range(1,17):
            for cs in ([rng.randbytes(32) for _ in range(n)],[bytes(32)]*n):
                for i,c in enumerate(cs):
                    golden,pin=reference(cs,i)
                    encoded=test(frame(1,n,i,b''.join(cs)),result(b'WIRE ',golden.hex().encode()),'encode')
                    wire=bytes.fromhex(encoded.splitlines()[0][5:].decode());assert len(wire)==180
                    f=frame(2,n,i,c+pin+wire);test(f,result(b'MATCH'),'roundtrip')
                    for pos in [21,53,85+20,85+52,85+84,85+116,85+148]:test(flip(f,pos),result(b'MISMATCH'),'changed_input')
                    if n>1:test(frame(2,n,(i+1)%n,c+pin+wire),result(b'MISMATCH'),'wrong_claim')
                    err(frame(2,n,i,c+pin+wire+b'\0'),94);err(frame(2,n,i,c+pin+wire[:-1]),94);err(frame(2,n,i,c+pin+flip(wire,0)),94)
                    err(frame(2,n,i,c+pin+wire[:4]+le(0)+wire[12:]),90)
                    err(frame(2,n,i,c+pin+wire[:12]+le(-1)+wire[20:]),92)
        zero=bytes(32)
        for n in [0,-1,17,2**63-1,-2**63]:err(frame(1,n,0,zero),90);err(frame(2,n,0,bytes(244)),90)
        for i in [-1,1,16,2**63-1]:err(frame(1,1,i,zero),92);err(frame(2,1,i,bytes(244)),92)
        for p in [b'',zero[:-1],zero+b'\0']:err(frame(1,1,0,p),91)
        for b in [b'',b'DMW1',frame(4,1,0,zero),frame(2,1,0,bytes(63))]:err(b,93)
        print(json.dumps({'profile':'native-dur-next-merkle-wire','compiler_sha256':H(compiler.read_bytes()).hex(),'native_sha256':H(bin.read_bytes()).hex(),'source_sha256':{n:H((src/n).read_bytes()).hex() for n in ('merkle_sdk.dur','merkle_wire.dur','wire_demo.dur')},'cases':sum(counts.values()),'counts':counts,'authority_checks':2,'passed':True},indent=2,sort_keys=True))
if __name__=='__main__':main()
