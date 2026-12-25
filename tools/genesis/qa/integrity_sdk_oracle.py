#!/usr/bin/env python3
"""Independent hashlib oracle for native DUR payload commitments and heads."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import random
import struct
import subprocess
import tempfile

def commit(salt,payload):
    return hashlib.sha256(b"DUR-INTEGRITY-PAYLOAD-V1"+salt+struct.pack("<q",len(payload))+payload).digest()
def head(sequence,previous,commitment):
    return hashlib.sha256(b"DUR-INTEGRITY-RECORD-V1"+struct.pack("<q",sequence)+previous+commitment).digest()
def frame(mode,*fields):
    return b"DIC1"+bytes([mode])+b"".join(fields)
def err(n):return f"ERR {n}\n0\n".encode()
def hashed(b):return ("HASH "+b.hex()+"\n0\n").encode()
def verify(a,b):return b"MATCH\n0\n" if a==b else b"MISMATCH\n0\n"
def oracle(data):
    n=len(data)
    if not 5<=n<=326 or data[:4]!=b"DIC1":return err(73)
    mode=data[4]
    if mode==1:
        if n<37:return err(73)
        if n-37>256:return err(71)
        return hashed(commit(data[5:37],data[37:]))
    if mode==2:
        if n<69:return err(73)
        if n-69>256:return err(71)
        return verify(data[5:37],commit(data[37:69],data[69:]))
    if mode==3:
        if n!=77:return err(73)
        sequence=struct.unpack_from("<q",data,5)[0]
        if sequence<0:return err(72)
        return hashed(head(sequence,data[13:45],data[45:77]))
    if mode==4:
        if n!=109:return err(73)
        sequence=struct.unpack_from("<q",data,37)[0]
        if sequence<0:return err(72)
        return verify(data[5:37],head(sequence,data[45:77],data[77:109]))
    return err(73)
def flip(data,idx):
    arr=bytearray(data);arr[idx]^=1;return bytes(arr)
def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def main():
    if not __debug__:raise SystemExit("Assertions required")
    parser=argparse.ArgumentParser()
    parser.add_argument("compiler",type=Path)
    parser.add_argument("--source-dir",type=Path,default=Path(__file__).resolve().parents[3]/"examples/genesis/integrity_sdk")
    args=parser.parse_args()
    compiler=args.compiler.resolve(strict=True)
    source=args.source_dir.resolve(strict=True)
    env=os.environ.copy()
    for key in ["DUR_STORAGE_ROOT","DUR_NET_ADDR"]:env.pop(key,None)
    with tempfile.TemporaryDirectory(prefix="dur-integrity-sdk-oracle-") as td:
        root=Path(td)
        suffix=".exe" if os.name=="nt" else ""
        binary=root/("integrity"+suffix)
        checks=root/("checks"+suffix)
        for file,out in [(source/"main.dur",binary),(source/"checks.dur",checks)]:
            subprocess.run([compiler,"check",file],check=True,env=env,timeout=60)
            subprocess.run([compiler,"build",file,out],check=True,env=env,timeout=240)
        check=subprocess.run([checks],capture_output=True,env=env,timeout=10)
        assert check.returncode==0 and check.stdout==b"42\n" and not check.stderr,check
        empty=subprocess.run([binary],capture_output=True,env=env,timeout=10)
        assert empty.returncode==0 and empty.stdout==b"-1\n" and not empty.stderr,empty
        store=root/"store";store.mkdir();casefile=store/"integrity.dic"
        fixture_env=dict(env,DUR_STORAGE_ROOT=str(store))
        missing=subprocess.run([binary],capture_output=True,env=fixture_env,timeout=10)
        assert missing.returncode==0 and missing.stdout==b"-2\n" and not missing.stderr,missing
        z=bytes(32)
        cases=[b"",b"DIC1",frame(0),frame(1,z[:-1]),frame(2,z,z[:-1]),frame(1,z,bytes(257)),frame(2,z,z,bytes(257)),frame(2,z,z,bytes(258)),b"NOPE"+frame(1,z)[4:]]
        rng=random.Random(46)
        for n in range(257):
            salt=rng.randbytes(32);payload=rng.randbytes(n)
            c=commit(salt,payload)
            first=frame(1,salt,payload);verify_payload=frame(2,c,salt,payload)
            cases.extend([first,verify_payload,flip(verify_payload,5),flip(verify_payload,37)])
            if payload:cases.append(flip(verify_payload,len(verify_payload)-1))
            previous=rng.randbytes(32);seq=n if n%2==0 else (1<<63)-1-n
            sequence=struct.pack("<q",seq)
            h=head(seq,previous,c)
            record=frame(3,sequence,previous,c)
            verify_record=frame(4,h,sequence,previous,c)
            cases.extend([record,verify_record,flip(verify_record,5),flip(verify_record,37),flip(verify_record,45),flip(verify_record,77),verify_record+b"\x00",record[:-1]])
        # Actual multi-record linkage fixture with independent trusted root.
        previous=z
        for seq in range(20):
            salt=rng.randbytes(32);payload=rng.randbytes(seq)
            c=commit(salt,payload);h=head(seq,previous,c)
            sequence=struct.pack("<q",seq)
            cases.extend([frame(3,sequence,previous,c),frame(4,h,sequence,previous,c)])
            if seq:cases.append(frame(4,h,sequence,z,c))
            previous=h
        for seq in [-1,-(1<<63)]:
            seqbytes=struct.pack("<q",seq);cases.extend([frame(3,seqbytes,z,z),frame(4,z,seqbytes,z,z)])
        counts={"hash":0,"match":0,"mismatch":0,"payload_limit":0,"sequence_error":0,"malformed":0}
        for data in cases:
            casefile.write_bytes(data)
            expected=oracle(data)
            actual=subprocess.run([binary],capture_output=True,env=fixture_env,timeout=10)
            assert actual.returncode==0 and actual.stdout==expected and not actual.stderr,(data.hex(),expected,actual)
            assert casefile.read_bytes()==data
            if expected.startswith(b"HASH"):counts["hash"]+=1
            elif expected==b"MATCH\n0\n":counts["match"]+=1
            elif expected==b"MISMATCH\n0\n":counts["mismatch"]+=1
            else:counts[{err(71):"payload_limit",err(72):"sequence_error",err(73):"malformed"}[expected]]+=1
        print(json.dumps({"profile":"native-dur-next-integrity-sdk","compiler_sha256":sha(compiler),"native_sha256":sha(binary),"source_sha256":{f.name:sha(f) for f in source.glob("*.dur")},"cases":len(cases),"counts":counts,"authority_and_pure_checks":3,"passed":True},sort_keys=True,indent=2))
if __name__=="__main__":main()
