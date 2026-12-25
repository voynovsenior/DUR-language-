#!/usr/bin/env python3
"""Independent Python SHA-256 reference for the bounded DUR Merkle SDK."""
import argparse, hashlib, json, os, random, struct, subprocess, tempfile
from pathlib import Path

def H(data): return hashlib.sha256(data).digest()
def le(n): return struct.pack('<q', n)
def tree(commits):
    n=len(commits)
    layer=[H(b'DUR-MERKLE-LEAF-V1'+le(n)+le(i)+commits[i]) if i<n else H(b'DUR-MERKLE-PAD-V1'+le(n)+le(i)) for i in range(16)]
    layers=[layer]
    while len(layer)>1:
        layer=[H(b'DUR-MERKLE-NODE-V1'+a+b) for a,b in zip(layer[::2],layer[1::2])];layers.append(layer)
    return layers

def proof(layers,i): return b''.join(layers[k][(i>>k)^1] for k in range(4))
def frame(mode,n,i,payload): return b'DMF1'+bytes([mode])+le(n)+le(i)+payload
def response(prefix, value=b''): return prefix+value+b'\n0\n'
def flip(x,i): return x[:i]+bytes([x[i]^1])+x[i+1:]
def main():
    assert __debug__
    p=argparse.ArgumentParser();p.add_argument('compiler',type=Path);p.add_argument('--source-dir',type=Path,default=Path(__file__).resolve().parents[3]/'examples/genesis/merkle_sdk');args=p.parse_args()
    compiler=args.compiler.resolve(strict=True);source=args.source_dir.resolve(strict=True)
    env=os.environ.copy();env.pop('DUR_STORAGE_ROOT',None);env.pop('DUR_NET_ADDR',None)
    with tempfile.TemporaryDirectory(prefix='dur-merkle-') as td:
        root=Path(td);binary=root/('merkle.exe' if os.name=='nt' else 'merkle');store=root/'store';store.mkdir();case=store/'merkle.dmf'
        subprocess.run([compiler,'check',source/'main.dur'],check=True,env=env,timeout=60)
        subprocess.run([compiler,'build',source/'main.dur',binary],check=True,env=env,timeout=240)
        def run(e):
            r=subprocess.run([binary],check=True,capture_output=True,env=e,timeout=10);assert not r.stderr,r;return r.stdout
        assert run(env)==b'-1\n';tenv=dict(env,DUR_STORAGE_ROOT=str(store));assert run(tenv)==b'-2\n'
        counts={}
        def test(data,expected,kind):
            case.write_bytes(data);actual=run(tenv);assert actual==expected,(kind,data.hex(),expected,actual);assert case.read_bytes()==data;counts[kind]=counts.get(kind,0)+1;return actual
        rng=random.Random(49)
        for n in range(1,17):
            for commits in ([rng.randbytes(32) for _ in range(n)],[bytes(32)]*n):
                ls=tree(commits);pin=ls[-1][0];wire=b''.join(commits)
                test(frame(1,n,0,wire),response(b'ROOT ',pin.hex().encode()),'root')
                for i,c in enumerate(commits):
                    pr=proof(ls,i)
                    out=test(frame(2,n,i,wire),response(b'PROOF ',pr.hex().encode()),'proof')
                    actual_pr=bytes.fromhex(out.splitlines()[0][6:].decode())
                    f=frame(3,n,i,c+actual_pr+pin)
                    test(f,response(b'MATCH'),'match')
                    # Confirm functional change rejection for each field.
                    for pos in [21,53,85,117,149,181]: test(flip(f,pos),response(b'MISMATCH'),'changed_input')
                    if n>1: test(frame(3,n,(i+1)%n,c+pr+pin),response(b'MISMATCH'),'wrong_position')
                if n>1 and commits[0]!=commits[-1]:
                    swapped=[commits[-1],*commits[1:-1],commits[0]]
                    test(frame(1,n,0,b''.join(swapped)),response(b'ROOT ',tree(swapped)[-1][0].hex().encode()),'reordered_root')
        def err(data,n): test(data,response(b'ERR ',str(n).encode()),'malformed')
        z=bytes(32)
        for n in [-1,0,17,2**63-1,-2**63]: err(frame(1,n,0,z),90);err(frame(3,n,0,bytes(192)),90)
        for i in [-1,1,16,2**63-1]: err(frame(2,1,i,z),92);err(frame(3,1,i,bytes(192)),92)
        for b in [b'',b'DMF1',frame(4,1,0,z),frame(1,1,1,z),frame(3,1,0,bytes(191)),frame(3,1,0,bytes(193)),frame(1,1,0,z)+bytes(512)]: err(b,93)
        for b in [z[:-1],z+b'\0',b'']: err(frame(1,1,0,b),91)
        print(json.dumps({'profile':'native-dur-next-merkle','compiler_sha256':H(compiler.read_bytes()).hex(),'native_sha256':H(binary.read_bytes()).hex(),'source_sha256':{f.name:H(f.read_bytes()).hex() for f in source.glob('*.dur')},'cases':sum(counts.values()),'counts':counts,'authority_checks':2,'passed':True},indent=2,sort_keys=True))
if __name__=='__main__':main()
