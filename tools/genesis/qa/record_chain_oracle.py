#!/usr/bin/env python3
"""Independent hashlib oracle for pinned native DUR bounded record chains."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import random
import struct
import subprocess
import tempfile

MAX=(1<<63)-1
def i64(v):return struct.pack("<q",v)
def head(seq,prior,c):return hashlib.sha256(b"DUR-INTEGRITY-RECORD-V1"+i64(seq)+prior+c).digest()
def build(first,previous,commitments):
    out=b"DCL1"+i64(len(commitments));current=previous
    for i,c in enumerate(commitments):
        seq=first+i;current=head(seq,current,c);out+=i64(seq)+c+current
    return out,current
def frame(mode,first,previous,pin,wire,commitment=b""):
    return b"DCF1"+bytes([mode])+i64(first)+previous+pin+commitment+wire
def err(n):return f"ERR {n}\n0\n".encode()
def oracle(data):
    n=len(data)
    if not 77<=n<=1273 or data[:4]!=b"DCF1":return err(85)
    op=data[4]
    first=struct.unpack_from("<q",data,5)[0]
    previous=data[13:45];expected=data[45:77]
    if op==1:wire=data[77:]
    elif op==2:
        if n<109:return err(85)
        commitment=data[77:109];wire=data[109:]
    else:return err(85)
    if not 12<=len(wire)<=1164 or wire[:4]!=b"DCL1":return err(80)
    count=struct.unpack_from("<q",wire,4)[0]
    if not 0<=count<=16 or len(wire)!=12+72*count:return err(80)
    if first<0 or (count and first+count-1>MAX):return err(82)
    current=previous;valid=True
    for i in range(count):
        at=12+72*i
        seq=struct.unpack_from("<q",wire,at)[0]
        if seq!=first+i:valid=False;break
        c=wire[at+8:at+40];recorded=wire[at+40:at+72]
        current=head(seq,current,c)
        if current!=recorded:valid=False;break
    valid=valid and current==expected
    if op==1:return b"MATCH\n0\n" if valid else b"MISMATCH\n0\n"
    if not valid:return err(83)
    if count==16:return err(84)
    if first+count>MAX:return err(82)
    seq=first+count
    appended=b"DCL1"+i64(count+1)+wire[12:]+i64(seq)+commitment+head(seq,current,commitment)
    return ("CHAIN "+appended.hex()+"\n0\n").encode()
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
    with tempfile.TemporaryDirectory(prefix="dur-record-chain-oracle-") as td:
        root=Path(td)
        suffix=".exe" if os.name=="nt" else ""
        binary=root/("chain"+suffix)
        checks=root/("checks"+suffix)
        for file,out in [(source/"chain_demo.dur",binary),(source/"chain_checks.dur",checks)]:
            subprocess.run([compiler,"check",file],check=True,env=env,timeout=60)
            subprocess.run([compiler,"build",file,out],check=True,env=env,timeout=240)
        check=subprocess.run([checks],capture_output=True,env=env,timeout=10)
        assert check.returncode==0 and check.stdout==b"42\n" and not check.stderr,check
        empty=subprocess.run([binary],capture_output=True,env=env,timeout=10)
        assert empty.returncode==0 and empty.stdout==b"-1\n" and not empty.stderr,empty
        store=root/"store";store.mkdir();casefile=store/"chain.dcf"
        fixture_env=dict(env,DUR_STORAGE_ROOT=str(store))
        missing=subprocess.run([binary],capture_output=True,env=fixture_env,timeout=10)
        assert missing.returncode==0 and missing.stdout==b"-2\n" and not missing.stderr,missing
        z=bytes(32);empty_wire=b"DCL1"+i64(0)
        cases=[b"",b"DCF1",frame(0,0,z,z,empty_wire),frame(1,0,z,z,b""),frame(2,0,z,z,b""),frame(1,-1,z,z,empty_wire),frame(1,MAX,z,z,b"DCL1"+i64(2)+bytes(144)),frame(1,0,z,z,b"DCL1"+i64(-1)),frame(1,0,z,z,b"DCL1"+i64(17)+bytes(17*72))]
        rng=random.Random(47)
        for n in range(17):
            for first in [0,42,MAX-max(n-1,0)]:
                prev=rng.randbytes(32)
                commits=[rng.randbytes(32) for i in range(n)]
                wire,pin=build(first,prev,commits)
                c=rng.randbytes(32)
                verify=frame(1,first,prev,pin,wire)
                append=frame(2,first,prev,pin,wire,c)
                cases.extend([verify,append,flip(verify,13),flip(verify,45),flip(append,45),verify+b"\x00",verify[:-1],flip(verify,77)])
                # Each record's sequence, commitment, and head must be independently checked.
                for i in range(n):
                    for field in [0,8,40]:
                        cases.extend([flip(verify,77+12+i*72+field),flip(append,109+12+i*72+field)])
                if n>1:
                    altered=b"DCL1"+i64(n)+wire[84:156]+wire[12:84]+wire[156:]
                    cases.append(frame(1,first,prev,pin,altered))
                    # An attacker rehashes the complete changed history; old trusted pin still fails.
                    changed=[flip(commits[0],0),*commits[1:]]
                    replacement,newpin=build(first,prev,changed)
                    cases.extend([frame(1,first,prev,pin,replacement),frame(2,first,prev,pin,replacement,c)])
        # Actual functional append replay: each output is used as the next input.
        wire=empty_wire;previous=rng.randbytes(32);pin=previous;first=7
        for n in range(16):
            c=rng.randbytes(32);data=frame(2,first,previous,pin,wire,c)
            casefile.write_bytes(data);expected=oracle(data)
            actual=subprocess.run([binary],capture_output=True,env=fixture_env,timeout=10)
            assert actual.returncode==0 and actual.stdout==expected and not actual.stderr,(data.hex(),expected,actual)
            assert casefile.read_bytes()==data
            newest=bytes.fromhex(actual.stdout.splitlines()[0].removeprefix(b"CHAIN ").decode())
            assert newest[12:len(wire)]==wire[12:];wire=newest;pin=wire[-32:]
            cases.append(frame(1,first,previous,pin,wire))
        counts={"match":0,"mismatch":0,"append":0,"malformed_wire":0,"sequence_error":0,"invalid_existing":0,"full":0,"bad_frame":0}
        for data in cases:
            casefile.write_bytes(data);expected=oracle(data)
            actual=subprocess.run([binary],capture_output=True,env=fixture_env,timeout=10)
            assert actual.returncode==0 and actual.stdout==expected and not actual.stderr,(data.hex(),expected,actual)
            assert casefile.read_bytes()==data
            if expected.startswith(b"CHAIN"):counts["append"]+=1
            elif expected==b"MATCH\n0\n":counts["match"]+=1
            elif expected==b"MISMATCH\n0\n":counts["mismatch"]+=1
            else:counts[{err(80):"malformed_wire",err(82):"sequence_error",err(83):"invalid_existing",err(84):"full",err(85):"bad_frame"}[expected]]+=1
        print(json.dumps({"profile":"native-dur-next-record-chain","compiler_sha256":sha(compiler),"native_sha256":sha(binary),"source_sha256":{n:sha(source/n) for n in ["integrity_sdk.dur","record_chain.dur","chain_demo.dur","chain_checks.dur"]},"cases":len(cases),"counts":counts,"actual_append_replay":16,"authority_and_pure_checks":3,"passed":True},sort_keys=True,indent=2))
if __name__=="__main__":main()
