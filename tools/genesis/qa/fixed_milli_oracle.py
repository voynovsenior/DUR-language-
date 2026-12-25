#!/usr/bin/env python3
"""Independent exact rational oracle for native DUR fixed-milli arithmetic."""
import argparse
from fractions import Fraction
import hashlib
import json
import os
from pathlib import Path
import random
import struct
import subprocess
import tempfile
MIN=-(1<<63)
MAX=(1<<63)-1
LIMIT=1000000000
def frame(op,a,b=0):return b"DFM1"+bytes([op])+struct.pack("<qq",a,b)
def err(n):return f"ERR {n}\n0\n".encode()
def oracle(data):
    if len(data)!=21 or data[:4]!=b"DFM1":return err(63)
    op=data[4]
    a,b=struct.unpack_from("<qq",data,5)
    if op==1:
        if b!=0:return err(63)
        if abs(a)>1000000:return err(60)
        result=a*1000
    elif op in (2,3,4,5):
        if abs(a)>LIMIT or abs(b)>LIMIT:return err(60)
        x=Fraction(a,1000);y=Fraction(b,1000)
        if op==2:z=x+y
        elif op==3:z=x-y
        elif op==4:z=x*y
        else:
            if b==0:return err(62)
            z=x/y
        result=int(z*1000) # exact rational truncation toward zero
    else:return err(63)
    if abs(result)>LIMIT:return err(61)
    return f"OK {result}\n0\n".encode()
def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def main():
    if not __debug__:raise SystemExit("Assertions required")
    parser=argparse.ArgumentParser()
    parser.add_argument("compiler",type=Path)
    parser.add_argument("--source-dir",type=Path,default=Path(__file__).resolve().parents[3]/"examples/genesis/fixed_milli")
    args=parser.parse_args()
    compiler=args.compiler.resolve(strict=True)
    source=args.source_dir.resolve(strict=True)
    env=os.environ.copy()
    for key in ["DUR_STORAGE_ROOT","DUR_NET_ADDR"]:env.pop(key,None)
    with tempfile.TemporaryDirectory(prefix="dur-fixed-milli-oracle-") as td:
        root=Path(td)
        suffix=".exe" if os.name=="nt" else ""
        binary=root/("fixed"+suffix)
        checks=root/("checks"+suffix)
        for file,out in [(source/"main.dur",binary),(source/"checks.dur",checks)]:
            subprocess.run([compiler,"check",file],check=True,env=env,timeout=60)
            subprocess.run([compiler,"build",file,out],check=True,env=env,timeout=240)
        check=subprocess.run([checks],capture_output=True,env=env,timeout=10)
        assert check.returncode==0 and check.stdout==b"42\n" and not check.stderr,check
        empty=subprocess.run([binary],capture_output=True,env=env,timeout=10)
        assert empty.returncode==0 and empty.stdout==b"-1\n" and not empty.stderr,empty
        store=root/"store";store.mkdir();casefile=store/"fixed.dfm"
        fixture_env=dict(env,DUR_STORAGE_ROOT=str(store))
        missing=subprocess.run([binary],capture_output=True,env=fixture_env,timeout=10)
        assert missing.returncode==0 and missing.stdout==b"-2\n" and not missing.stderr,missing
        edges=[MIN,-LIMIT-1,-LIMIT,-LIMIT+1,-1000001,-1000000,-1000,-999,-500,-1,0,1,500,999,1000,1000000,1000001,LIMIT-1,LIMIT,LIMIT+1,MAX]
        cases=[b"",b"DFM1",frame(0,0),frame(6,1),frame(1,1,2),frame(1,1)[:-1],frame(2,1,2)+b"\x00",b"NOPE"+frame(1,1)[4:]]
        for a in edges:
            cases.append(frame(1,a))
            for b in edges:
                cases.extend(frame(op,a,b) for op in (2,3,4,5))
        rng=random.Random(45)
        for _ in range(250):
            a=rng.randrange(-LIMIT,LIMIT+1)
            b=rng.choice([rng.randrange(-LIMIT,LIMIT+1),rng.randrange(-1100,1101)])
            cases.extend(frame(op,a,b) for op in (2,3,4,5))
        counts={"valid":0,"input_domain":0,"result_domain":0,"divide_zero":0,"malformed":0}
        for data in cases:
            casefile.write_bytes(data)
            expected=oracle(data)
            actual=subprocess.run([binary],capture_output=True,env=fixture_env,timeout=10)
            assert actual.returncode==0 and actual.stdout==expected and not actual.stderr,(data.hex(),expected,actual)
            assert casefile.read_bytes()==data
            if expected.startswith(b"OK"):counts["valid"]+=1
            else:counts[{err(60):"input_domain",err(61):"result_domain",err(62):"divide_zero",err(63):"malformed"}[expected]]+=1
        print(json.dumps({"profile":"native-dur-next-fixed-milli","compiler_sha256":sha(compiler),"native_sha256":sha(binary),"source_sha256":{f.name:sha(f) for f in source.glob("*.dur")},"cases":len(cases),"counts":counts,"authority_and_pure_checks":3,"passed":True},sort_keys=True,indent=2))
if __name__=="__main__":main()
