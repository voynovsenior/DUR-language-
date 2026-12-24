#!/usr/bin/env python3
"""Independent bisect oracle for a native DUR Next sorted collection module."""
import argparse
import bisect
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
def frame(values,key):
    return b"DCS1"+bytes([len(values)])+struct.pack("<q",key)+struct.pack("<"+"q"*len(values),*values)
def oracle(data):
    if not 13 <= len(data) <= 533 or data[:4] != b"DCS1":
        return b"ERR 20\n0\n"
    n=data[4]
    if n > 64 or len(data)!=13+8*n:
        return b"ERR 20\n0\n"
    key=struct.unpack_from("<q",data,5)[0]
    values=list(struct.unpack_from("<"+"q"*n,data,13))
    if values!=sorted(values):
        return b"ERR 21\n0\n"
    lower=bisect.bisect_left(values,key)
    upper=bisect.bisect_right(values,key)
    first=lower if lower<upper else -1
    return f"OK {lower} {upper} {first}\n0\n".encode()
def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()
def main():
    if not __debug__:raise SystemExit("Assertions required")
    parser=argparse.ArgumentParser()
    parser.add_argument("compiler",type=Path)
    parser.add_argument("--source-dir",type=Path,default=Path(__file__).resolve().parents[3]/"examples/genesis/collections")
    args=parser.parse_args()
    compiler=args.compiler.resolve(strict=True)
    source=args.source_dir.resolve(strict=True)
    env=os.environ.copy()
    for key in ["DUR_STORAGE_ROOT","DUR_NET_ADDR"]:
        env.pop(key,None)
    with tempfile.TemporaryDirectory(prefix="dur-sorted-oracle-") as td:
        root=Path(td)
        suffix=".exe" if os.name=="nt" else ""
        binary=root/("sorted"+suffix)
        checks=root/("checks"+suffix)
        for file,out in [(source/"main.dur",binary),(source/"checks.dur",checks)]:
            subprocess.run([compiler,"check",file],check=True,env=env,timeout=60)
            subprocess.run([compiler,"build",file,out],check=True,env=env,timeout=240)
        check=subprocess.run([checks],capture_output=True,env=env,timeout=10)
        assert check.returncode==0 and check.stdout==b"42\n" and not check.stderr,check
        empty=subprocess.run([binary],capture_output=True,env=env,timeout=10)
        assert empty.returncode==0 and empty.stdout==b"-1\n" and not empty.stderr,empty
        store=root/"store";store.mkdir();casefile=store/"sorted.dcs"
        fixture_env=dict(env,DUR_STORAGE_ROOT=str(store))
        missing=subprocess.run([binary],capture_output=True,env=fixture_env,timeout=10)
        assert missing.returncode==0 and missing.stdout==b"-2\n" and not missing.stderr,missing
        edges=[MIN,MIN+1,-2,-1,0,1,2,MAX-1,MAX]
        cases=[b"",b"DCS1",b"X"*534,frame([],0)+b"\x00",b"NOPE"+frame([],0)[4:],frame([1],2)[:-1],frame([0]*65,0)]
        for n in range(65):
            # Each legal cardinality, duplicate groups, gaps and signed extremes.
            values=sorted([edges[i%len(edges)] for i in range(n)])
            for key in edges:
                cases.append(frame(values,key))
            if n>1:
                cases.append(frame([1]+[0]*(n-1),0))
        rng=random.Random(41)
        for _ in range(200):
            n=rng.randrange(65)
            values=sorted(rng.randrange(MIN,MAX+1) for _ in range(n))
            key=rng.choice(values) if values and rng.randrange(2) else rng.randrange(MIN,MAX+1)
            cases.append(frame(values,key))
        counts={"ok":0,"size_or_frame_error":0,"unsorted_error":0}
        for data in cases:
            casefile.write_bytes(data)
            expected=oracle(data)
            actual=subprocess.run([binary],capture_output=True,env=fixture_env,timeout=10)
            assert actual.returncode==0 and actual.stdout==expected and not actual.stderr,(data.hex(),expected,actual)
            assert casefile.read_bytes()==data
            counts["ok" if expected.startswith(b"OK") else "size_or_frame_error" if expected.startswith(b"ERR 20") else "unsorted_error"]+=1
        print(json.dumps({"profile":"native-dur-next-sorted-i64","compiler_sha256":sha(compiler),"native_sha256":sha(binary),"source_sha256":{f.name:sha(f) for f in source.glob("*.dur")},"cases":len(cases),"counts":counts,"authority_and_pure_checks":3,"passed":True},sort_keys=True,indent=2))
if __name__=="__main__":
    main()
