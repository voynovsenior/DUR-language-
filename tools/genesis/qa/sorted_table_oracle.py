#!/usr/bin/env python3
"""Independent dict/sorted oracle for native DUR immutable sorted tables."""
import argparse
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
def frame(op,rows,key,value=0):
    return b"DMP1"+bytes([op,len(rows)])+struct.pack("<qq",key,value)+b"".join(struct.pack("<qq",*r) for r in rows)
def err(n):return f"ERR {n}\n0\n".encode()
def oracle(data):
    if not 22<=len(data)<=1062 or data[:4]!=b"DMP1":return err(53)
    mode,count=data[4:6]
    if count>65 or len(data)!=22+count*16:return err(53)
    key,value=struct.unpack_from("<qq",data,6)
    if mode not in (1,2,3) or (mode in (1,3) and value!=0):return err(53)
    if count>64:return err(50)
    rows=list(struct.iter_unpack("<qq",data[22:]))
    if any(rows[i-1][0]>=rows[i][0] for i in range(1,len(rows))):return err(51)
    table=dict(rows)
    if mode==1:
        return (f"FOUND {table[key]}\n0\n" if key in table else "MISSING\n0\n").encode()
    if mode==2:
        if key not in table and len(table)==64:return err(52)
        table[key]=value
    else:table.pop(key,None)
    return ("OK "+" ".join(map(str,[len(table),*(v for r in sorted(table.items()) for v in r)]))+"\n0\n").encode()
def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def main():
    if not __debug__:raise SystemExit("Assertions required")
    parser=argparse.ArgumentParser()
    parser.add_argument("compiler",type=Path)
    parser.add_argument("--source-dir",type=Path,default=Path(__file__).resolve().parents[3]/"examples/genesis/sorted_table")
    args=parser.parse_args()
    compiler=args.compiler.resolve(strict=True)
    source=args.source_dir.resolve(strict=True)
    env=os.environ.copy()
    for key in ["DUR_STORAGE_ROOT","DUR_NET_ADDR"]:env.pop(key,None)
    with tempfile.TemporaryDirectory(prefix="dur-sorted-table-oracle-") as td:
        root=Path(td)
        suffix=".exe" if os.name=="nt" else ""
        binary=root/("table"+suffix)
        checks=root/("checks"+suffix)
        for file,out in [(source/"main.dur",binary),(source/"checks.dur",checks)]:
            subprocess.run([compiler,"check",file],check=True,env=env,timeout=60)
            subprocess.run([compiler,"build",file,out],check=True,env=env,timeout=240)
        check=subprocess.run([checks],capture_output=True,env=env,timeout=10)
        assert check.returncode==0 and check.stdout==b"42\n" and not check.stderr,check
        empty=subprocess.run([binary],capture_output=True,env=env,timeout=10)
        assert empty.returncode==0 and empty.stdout==b"-1\n" and not empty.stderr,empty
        store=root/"store";store.mkdir();casefile=store/"table.dmp"
        fixture_env=dict(env,DUR_STORAGE_ROOT=str(store))
        missing=subprocess.run([binary],capture_output=True,env=fixture_env,timeout=10)
        assert missing.returncode==0 and missing.stdout==b"-2\n" and not missing.stderr,missing
        cases=[b"",b"DMP1",b"X"*1063,b"NOPE"+frame(1,[],0)[4:],frame(4,[],0),frame(1,[],0,1),frame(3,[],0,-1),frame(1,[],0)+b"\x00",frame(2,[(1,2)],1)[:-1]]
        edges=[MIN,MIN+1,-1,0,1,MAX-1,MAX]
        for n in range(66):
            rows=[(i*2-64,(-1)**i*i) for i in range(n)]
            keys=[MIN,MAX,0]
            if rows:keys.extend([rows[0][0],rows[-1][0],rows[len(rows)//2][0],rows[0][0]+1])
            for key in keys:
                cases.extend([frame(1,rows,key),frame(2,rows,key,MAX),frame(3,rows,key)])
            if n>1:
                dup=[rows[0],rows[0],*rows[2:]]
                unsorted=[rows[1],rows[0],*rows[2:]]
                for op in (1,2,3):
                    cases.extend([frame(op,dup,rows[0][0]),frame(op,unsorted,rows[0][0])])
        rng=random.Random(44)
        for _ in range(180):
            n=rng.randrange(65)
            keys=sorted(set(rng.randrange(MIN,MAX+1) for _ in range(n)))
            rows=[(k,rng.randrange(MIN,MAX+1)) for k in keys]
            key=rng.choice(keys) if keys and rng.randrange(2) else rng.randrange(MIN,MAX+1)
            cases.extend([frame(1,rows,key),frame(2,rows,key,rng.choice(edges)),frame(3,rows,key)])
        counts={"lookup":0,"upsert":0,"remove":0,"invalid_length":0,"invalid_order":0,"capacity":0,"malformed":0}
        for data in cases:
            casefile.write_bytes(data)
            expected=oracle(data)
            actual=subprocess.run([binary],capture_output=True,env=fixture_env,timeout=10)
            assert actual.returncode==0 and actual.stdout==expected and not actual.stderr,(data.hex(),expected,actual)
            assert casefile.read_bytes()==data
            if expected.startswith(b"ERR"):
                counts[{b"ERR 50\n0\n":"invalid_length",b"ERR 51\n0\n":"invalid_order",b"ERR 52\n0\n":"capacity",b"ERR 53\n0\n":"malformed"}[expected]]+=1
            else:counts[{1:"lookup",2:"upsert",3:"remove"}[data[4]]]+=1
        print(json.dumps({"profile":"native-dur-next-sorted-table","compiler_sha256":sha(compiler),"native_sha256":sha(binary),"source_sha256":{f.name:sha(f) for f in source.glob("*.dur")},"cases":len(cases),"counts":counts,"authority_and_pure_checks":3,"passed":True},sort_keys=True,indent=2))
if __name__=="__main__":main()
