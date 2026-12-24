#!/usr/bin/env python3
"""Independent struct oracle for native DUR canonical signed i64 vector encoding."""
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
def payload(values):
    return struct.pack("<"+"q"*len(values),*values)
def wire(values):
    return b"DVI1"+struct.pack("<q",len(values))+payload(values)
def encode_frame(values):
    return bytes([1,len(values)])+payload(values)
def decode_frame(values):
    return b"\x02"+wire(values)
def err(n):
    return f"ERR {n}\n0\n".encode()
def oracle(data):
    if not 1<=len(data)<=525:return err(40)
    mode=data[0]
    if mode==1:
        if len(data)<2:return err(40)
        count=data[1]
        if count>64 or len(data)!=2+8*count:return err(40)
        values=struct.unpack_from("<"+"q"*count,data,2)
        return ("OK "+wire(values).hex()+"\n0\n").encode()
    if mode==2:
        encoded=data[1:]
        if not 12<=len(encoded)<=524:return err(40)
        if encoded[:4]!=b"DVI1":return err(41)
        count=struct.unpack_from("<q",encoded,4)[0]
        if not 0<=count<=64 or len(encoded)!=12+8*count:return err(40)
        values=struct.unpack_from("<"+"q"*count,encoded,12)
        return ("OK "+" ".join(map(str,[count,*values]))+"\n0\n").encode()
    return err(42)
def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()
def main():
    if not __debug__:raise SystemExit("Assertions required")
    parser=argparse.ArgumentParser()
    parser.add_argument("compiler",type=Path)
    parser.add_argument("--source-dir",type=Path,default=Path(__file__).resolve().parents[3]/"examples/genesis/vector_wire")
    args=parser.parse_args()
    compiler=args.compiler.resolve(strict=True)
    source=args.source_dir.resolve(strict=True)
    env=os.environ.copy()
    for key in ["DUR_STORAGE_ROOT","DUR_NET_ADDR"]:
        env.pop(key,None)
    with tempfile.TemporaryDirectory(prefix="dur-vector-wire-oracle-") as td:
        root=Path(td)
        suffix=".exe" if os.name=="nt" else ""
        binary=root/("vector"+suffix)
        checks=root/("checks"+suffix)
        for file,out in [(source/"main.dur",binary),(source/"checks.dur",checks)]:
            subprocess.run([compiler,"check",file],check=True,env=env,timeout=60)
            subprocess.run([compiler,"build",file,out],check=True,env=env,timeout=240)
        check=subprocess.run([checks],capture_output=True,env=env,timeout=10)
        assert check.returncode==0 and check.stdout==b"42\n" and not check.stderr,check
        empty=subprocess.run([binary],capture_output=True,env=env,timeout=10)
        assert empty.returncode==0 and empty.stdout==b"-1\n" and not empty.stderr,empty
        store=root/"store";store.mkdir();casefile=store/"vector.dvi"
        fixture_env=dict(env,DUR_STORAGE_ROOT=str(store))
        missing=subprocess.run([binary],capture_output=True,env=fixture_env,timeout=10)
        assert missing.returncode==0 and missing.stdout==b"-2\n" and not missing.stderr,missing
        edges=[MIN,MIN+1,-(1<<32),-1,0,1,1<<32,MAX-1,MAX]
        cases=[b"",b"\x01",b"\x02",b"\x03",b"\xff",bytes(526),encode_frame([0]*65),decode_frame([0]*65)]
        for n in range(65):
            values=[edges[i%len(edges)] for i in range(n)]
            cases.extend([encode_frame(values),decode_frame(values),
                          encode_frame(values)+b"\x00",decode_frame(values)+b"\x00",
                          encode_frame(values)[:-1],decode_frame(values)[:-1]])
            bad_magic=bytearray(decode_frame(values));bad_magic[2]^=1
            cases.append(bytes(bad_magic))
        for count in [-1,MIN,MAX,65,1234567]:
            cases.append(b"\x02DVI1"+struct.pack("<q",count))
        rng=random.Random(43)
        for _ in range(200):
            n=rng.randrange(65)
            values=[rng.randrange(MIN,MAX+1) for _ in range(n)]
            cases.extend([encode_frame(values),decode_frame(values)])
        counts={"encoded":0,"decoded":0,"length_error":0,"magic_error":0,"mode_error":0}
        for data in cases:
            casefile.write_bytes(data)
            expected=oracle(data)
            actual=subprocess.run([binary],capture_output=True,env=fixture_env,timeout=10)
            assert actual.returncode==0 and actual.stdout==expected and not actual.stderr,(data.hex(),expected,actual)
            assert casefile.read_bytes()==data
            if expected.startswith(b"OK"):counts["encoded" if data[0]==1 else "decoded"]+=1
            elif expected.startswith(b"ERR 40"):counts["length_error"]+=1
            elif expected.startswith(b"ERR 41"):counts["magic_error"]+=1
            else:counts["mode_error"]+=1
        print(json.dumps({"profile":"native-dur-next-vector-wire","compiler_sha256":sha(compiler),"native_sha256":sha(binary),"source_sha256":{f.name:sha(f) for f in source.glob("*.dur")},"cases":len(cases),"counts":counts,"authority_and_pure_checks":3,"passed":True},sort_keys=True,indent=2))
if __name__=="__main__":
    main()
