#!/usr/bin/env python3
"""Independent bigint oracle for native DUR checked abs, gcd and lcm."""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import random
import struct
import subprocess
import tempfile

MIN = -(1 << 63)
MAX = (1 << 63) - 1
def frame(op,a,b):
    return b"DIM1"+bytes([op])+struct.pack("<qq",a,b)
def oracle(data):
    if len(data)!=21 or data[:4]!=b"DIM1":
        return b"ERR 31\n0\n"
    op=data[4]
    a,b=struct.unpack_from("<qq",data,5)
    if op==1 and b==0:value=abs(a)
    elif op==2:value=math.gcd(a,b)
    elif op==3:value=math.lcm(a,b)
    else:return b"ERR 31\n0\n"
    if value>MAX:return b"ERR 30\n0\n"
    return f"OK {value}\n0\n".encode()
def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()
def main():
    if not __debug__:raise SystemExit("Assertions required")
    parser=argparse.ArgumentParser()
    parser.add_argument("compiler",type=Path)
    parser.add_argument("--source-dir",type=Path,default=Path(__file__).resolve().parents[3]/"examples/genesis/integer_math")
    args=parser.parse_args()
    compiler=args.compiler.resolve(strict=True)
    source=args.source_dir.resolve(strict=True)
    env=os.environ.copy()
    for key in ["DUR_STORAGE_ROOT","DUR_NET_ADDR"]:
        env.pop(key,None)
    with tempfile.TemporaryDirectory(prefix="dur-integer-math-oracle-") as td:
        root=Path(td)
        suffix=".exe" if os.name=="nt" else ""
        binary=root/("math"+suffix)
        checks=root/("checks"+suffix)
        for file,out in [(source/"main.dur",binary),(source/"checks.dur",checks)]:
            subprocess.run([compiler,"check",file],check=True,env=env,timeout=60)
            subprocess.run([compiler,"build",file,out],check=True,env=env,timeout=240)
        check=subprocess.run([checks],capture_output=True,env=env,timeout=10)
        assert check.returncode==0 and check.stdout==b"42\n" and not check.stderr,check
        empty=subprocess.run([binary],capture_output=True,env=env,timeout=10)
        assert empty.returncode==0 and empty.stdout==b"-1\n" and not empty.stderr,empty
        store=root/"store";store.mkdir();casefile=store/"integer.dim"
        fixture_env=dict(env,DUR_STORAGE_ROOT=str(store))
        missing=subprocess.run([binary],capture_output=True,env=fixture_env,timeout=10)
        assert missing.returncode==0 and missing.stdout==b"-2\n" and not missing.stderr,missing
        edges=[MIN,MIN+1,-(1<<32),-3037000500,-3037000499,-42,-2,-1,0,1,2,42,3037000499,3037000500,1<<32,MAX-1,MAX]
        cases=[b"",b"DIM1",frame(2,1,2)[:-1],frame(2,1,2)+b"\x00",b"NOPE"+frame(2,1,2)[4:],frame(4,1,2),frame(1,1,2)]
        for a in edges:
            cases.append(frame(1,a,0))
            for b in edges:
                cases.extend([frame(2,a,b),frame(3,a,b)])
        # Consecutive Fibonacci values maximize Euclidean algorithm iterations.
        a,b=0,1
        while b<=MAX:
            for sa,sb in [(1,1),(-1,1),(1,-1),(-1,-1)]:
                cases.append(frame(2,sa*a,sb*b))
            a,b=b,a+b
        rng=random.Random(42)
        for _ in range(300):
            a=rng.randrange(MIN,MAX+1);b=rng.randrange(MIN,MAX+1)
            cases.extend([frame(1,a,0),frame(2,a,b),frame(3,a,b)])
            x=rng.randrange(-1000000,1000001);y=rng.randrange(-1000000,1000001)
            cases.extend([frame(2,x,y),frame(3,x,y)])
        counts={"ok":0,"overflow":0,"malformed":0}
        for data in cases:
            casefile.write_bytes(data)
            expected=oracle(data)
            actual=subprocess.run([binary],capture_output=True,env=fixture_env,timeout=10)
            assert actual.returncode==0 and actual.stdout==expected and not actual.stderr,(data.hex(),expected,actual)
            assert casefile.read_bytes()==data
            counts["ok" if expected.startswith(b"OK") else "overflow" if expected.startswith(b"ERR 30") else "malformed"]+=1
        print(json.dumps({"profile":"native-dur-next-integer-math","compiler_sha256":sha(compiler),"native_sha256":sha(binary),"source_sha256":{f.name:sha(f) for f in source.glob("*.dur")},"cases":len(cases),"counts":counts,"authority_and_pure_checks":3,"passed":True},sort_keys=True,indent=2))
if __name__=="__main__":
    main()
