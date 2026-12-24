#!/usr/bin/env python3
"""Independent bigint oracle for actual native DUR tensor subset."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import random
import struct
import subprocess
import tempfile

MIN = -(1 << 63)
MAX = (1 << 63) - 1

def checked(value):
    if not MIN <= value <= MAX:
        raise OverflowError
    return value

def fold(values):
    total = 0
    for value in values:
        total = checked(total + value)
    return total

def oracle(data):
    if not 8 <= len(data) <= 1032 or data[:4] != b"DTA1":
        return "ERR 10"
    op, r, k, c = data[4:8]
    try:
        if op in (1, 2):
            if not (1 <= r <= 64 and k == 0 and c == 0):
                return "ERR 10"
            count = r * (2 if op == 1 else 1)
            if len(data) != 8 + count * 8:
                return "ERR 10"
            a = struct.unpack_from("<" + "q" * count, data, 8)
            values = [fold(checked(a[i] * a[i+r]) for i in range(r))] if op == 1 else [fold(a)]
        elif op == 3:
            if not all(1 <= dim <= 8 for dim in (r,k,c)):
                return "ERR 10"
            if len(data) != 8 + (r*k+k*c)*8:
                return "ERR 10"
            a = struct.unpack_from("<" + "q" * (r*k+k*c), data, 8)
            values = [fold(checked(a[i*k+x] * a[r*k+x*c+j]) for x in range(k))
                      for i in range(r) for j in range(c)]
        else:
            return "ERR 10"
    except OverflowError:
        return "ERR 11"
    return "\n".join([f"OK {len(values)}",*map(str,values)])

def frame(op,r,k,c,values):
    return b"DTA1"+bytes([op,r,k,c])+struct.pack("<"+"q"*len(values),*values)

def main():
    if not __debug__:
        raise SystemExit("Oracle checks require assertions: unset PYTHONOPTIMIZE and run without -O.")
    parser=argparse.ArgumentParser()
    parser.add_argument("compiler",type=Path)
    parser.add_argument("--source-dir",type=Path,default=Path(__file__).resolve().parents[3]/"examples/genesis/tensor")
    parser.add_argument("--boundary-sweep",action="store_true",help="Include all 512 legal matrix shapes and exact product limits")
    args=parser.parse_args()
    compiler=args.compiler.resolve();source=args.source_dir.resolve()
    env=os.environ.copy()
    for key in ["DUR_STORAGE_ROOT","DUR_NET_ADDR"]:
        env.pop(key,None)
    with tempfile.TemporaryDirectory(prefix="dur-tensor-oracle-") as td:
        root=Path(td)
        suffix=".exe" if os.name=="nt" else ""
        binary=root/("tensor"+suffix)
        checks=root/("tensor-checks"+suffix)
        for file,out in [(source/"main.dur",binary),(source/"checks.dur",checks)]:
            subprocess.run([compiler,"check",file],check=True,env=env,timeout=60)
            subprocess.run([compiler,"build",file,out],check=True,env=env,timeout=240)
        check=subprocess.run([checks],capture_output=True,env=env,timeout=10)
        assert check.returncode==0 and check.stdout==b"42\n" and not check.stderr,check
        store=root/"store";store.mkdir();casefile=store/"tensor.dta"
        absent=subprocess.run([binary],capture_output=True,env=env,timeout=10)
        assert absent.returncode==0 and absent.stdout==b"-1\n" and not absent.stderr,absent
        fixture_env=dict(env,DUR_STORAGE_ROOT=str(store))
        absent=subprocess.run([binary],capture_output=True,env=fixture_env,timeout=10)
        assert absent.returncode==0 and absent.stdout==b"-2\n" and not absent.stderr,absent
        cases=[
            frame(1,3,0,0,[1,2,3,4,5,6]), # dot 32
            frame(2,3,0,0,[1,-2,3]),
            frame(3,2,3,2,[1,2,3,4,5,6,7,8,9,10,11,12]),
            frame(3,8,8,8,[1]*128),frame(1,64,0,0,[1]*128),frame(2,64,0,0,[-1]*64),
            frame(1,1,0,0,[MIN,-1]),frame(1,1,0,0,[MIN,1]),
            frame(1,1,0,0,[MAX,2]),frame(1,1,0,0,[MAX,0]),
            frame(1,1,0,0,[-MAX,-1]),frame(1,1,0,0,[MIN,0]),
            frame(2,3,0,0,[MAX,1,-1]),frame(2,3,0,0,[MIN,-1,1]),
            frame(2,2,0,0,[MIN,MAX]),frame(2,2,0,0,[MAX,MIN]),
            frame(3,1,2,2,[MAX,1,0,1,0,1]), # late matrix output sum overflow (no partial result)
            b"", b"DTA1", b"DTA1\xff\x01\x00\x00",frame(1,0,0,0,[]),
            frame(2,65,0,0,[0]*65),frame(3,9,1,1,[1]*10),
            frame(3,1,0,1,[]),frame(1,1,1,0,[1,2]),frame(1,2,0,0,[1,2]),
            frame(2,1,0,0,[1])+b"\x00",b"X"*1033,
        ]
        rng=random.Random(38)
        edges=[MIN,MIN+1,-MAX,-(1<<32),-1,0,1,2,1<<32,MAX-1,MAX]
        # Cartesian sign/boundary coverage including MIN/-1 and near squares.
        for a in edges:
            for b in edges:
                cases.append(frame(1,1,0,0,[a,b]))
                cases.append(frame(2,2,0,0,[a,b]))
        for _ in range(160):
            n=rng.randrange(1,65)
            cases.append(frame(1,n,0,0,[rng.randrange(-10000,10001) for _ in range(2*n)]))
            cases.append(frame(2,n,0,0,[rng.choice(edges) for _ in range(n)]))
        for _ in range(140):
            r,k,c=(rng.randrange(1,9) for _ in range(3))
            values=[rng.randrange(-10000,10001) for _ in range(r*k+k*c)]
            cases.append(frame(3,r,k,c,values))
        for _ in range(40):
            r,k,c=(rng.randrange(1,9) for _ in range(3))
            cases.append(frame(3,r,k,c,[rng.choice(edges) for _ in range(r*k+k*c)]))
        for _ in range(80):
            cases.append(bytes(rng.choices(range(256),k=rng.randrange(0,1040))))
        if args.boundary_sweep:
            for r in range(1,9):
                for k in range(1,9):
                    for c in range(1,9):
                        values=[(i * 13 + 5) % 17 - 8 for i in range(r*k + k*c)]
                        cases.append(frame(3,r,k,c,values))
            for a in (2,3,7,17,257,65537,3037000499,3037000500):
                for sign in (-1,1):
                    mul=a*sign
                    for lim in (MIN,MAX):
                        q=lim//mul
                        for b in (q-1,q,q+1):
                            if MIN<=b<=MAX:
                                cases.append(frame(1,1,0,0,[mul,b]))
        counts={"OK":0,"ERR 10":0,"ERR 11":0}
        for i,data in enumerate(cases):
            casefile.write_bytes(data)
            expected=oracle(data)
            actual=subprocess.run([binary],capture_output=True,env=fixture_env,timeout=15)
            assert actual.returncode==0 and not actual.stderr,(i,actual)
            assert actual.stdout==expected.encode("ascii")+b"\n0\n",(i,expected[:300],actual.stdout[:300])
            assert casefile.read_bytes()==data
            counts["OK" if expected.startswith("OK") else expected]+=1
        print(json.dumps({"profile":"dur-native-int-tensor-oracle-v1","native_cases":len(cases),
                          "valid":counts["OK"],"shape_wire_rejections":counts["ERR 10"],
                          "overflow_rejections":counts["ERR 11"],"direct_api_and_authority_checks":3,
                          "compiler_sha256":hashlib.sha256(compiler.read_bytes()).hexdigest(),
                          "tensor_source_sha256":hashlib.sha256((source/"tensor.dur").read_bytes()).hexdigest(),
                          "native_tensor_sha256":hashlib.sha256(binary.read_bytes()).hexdigest(),
                          "scope":"CPU checked i64 vector dot, sum and rank-two matmul; no GPU/ONNX/training"},sort_keys=True))

if __name__=="__main__":
    main()
