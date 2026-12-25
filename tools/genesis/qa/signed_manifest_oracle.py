#!/usr/bin/env python3
"""Independent Python cryptography Ed25519 + hashlib oracle for native DUR.
Deterministic public RFC 8032 TEST seed only. No private-key file created.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import random
import struct
import subprocess
import tempfile

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

MIN=-(1<<63)
MAX=(1<<63)-1
DOMAIN=b"DUR-SIGNED-MANIFEST-V1"
def manifest(target,revision,artifact):
    return b"DSM1"+target+struct.pack("<qq",revision,len(artifact))+hashlib.sha256(artifact).digest()
def frame(key,target,minimum,body,sig,artifact):
    return b"DSF1"+key+target+struct.pack("<q",minimum)+body+sig+artifact
def err(n):return f"ERR {n}\n0\n".encode()
def oracle(data):
    n=len(data)
    if not 224<=n<=4321 or data[:4]!=b"DSF1":return err(94)
    pk=data[4:36];target=data[36:68];minimum=struct.unpack_from("<q",data,68)[0]
    body=data[76:160];sig=data[160:224];artifact=data[224:]
    if body[:4]!=b"DSM1":return err(91)
    revision,size=struct.unpack_from("<qq",body,36)
    if revision<0 or minimum<0:return err(92)
    if not 0<=size<=4096 or len(artifact)>4096:return err(93)
    if target!=body[4:36] or revision<minimum or size!=len(artifact) or body[52:]!=hashlib.sha256(artifact).digest():return b"MISMATCH\n0\n"
    try:
        Ed25519PublicKey.from_public_bytes(pk).verify(sig,DOMAIN+body)
    except (InvalidSignature,ValueError):
        return b"MISMATCH\n0\n"
    return b"MATCH\n0\n"
def flip(data,idx):
    arr=bytearray(data);arr[idx]^=1;return bytes(arr)
def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def main():
    if not __debug__:raise SystemExit("Assertions required")
    parser=argparse.ArgumentParser()
    parser.add_argument("compiler",type=Path)
    parser.add_argument("--source-dir",type=Path,default=Path(__file__).resolve().parents[3]/"examples/genesis/signed_manifest")
    args=parser.parse_args()
    compiler=args.compiler.resolve(strict=True)
    source=args.source_dir.resolve(strict=True)
    env=os.environ.copy()
    for key in ["DUR_STORAGE_ROOT","DUR_NET_ADDR"]:env.pop(key,None)
    # RFC 8032 section 7.1 TEST 1 seed, public fixture, deliberately not secret.
    signing_key=Ed25519PrivateKey.from_private_bytes(bytes.fromhex("9d61b19deffd5a60ba844af492ec2cc4"+"4449c5697b326919703bac031cae7f60"))
    pk=signing_key.public_key().public_bytes_raw()
    assert pk.hex()=="d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a"
    assert signing_key.sign(b"").hex()==("e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e06522490155"+"5fb8821590a33bacc61e39701cf9b46bd25bf5f0595bbe24655141438e7a100b")
    # Second deliberately public deterministic test key for wrong-authority cases.
    other=Ed25519PrivateKey.from_private_bytes(bytes(range(32)))
    other_pk=other.public_key().public_bytes_raw()
    with tempfile.TemporaryDirectory(prefix="dur-signed-manifest-oracle-") as td:
        root=Path(td)
        suffix=".exe" if os.name=="nt" else ""
        binary=root/("signed"+suffix)
        checks=root/("checks"+suffix)
        for file,out in [(source/"main.dur",binary),(source/"checks.dur",checks)]:
            subprocess.run([compiler,"check",file],check=True,env=env,timeout=60)
            subprocess.run([compiler,"build",file,out],check=True,env=env,timeout=240)
        check=subprocess.run([checks],capture_output=True,env=env,timeout=10)
        assert check.returncode==0 and check.stdout==b"42\n" and not check.stderr,check
        empty=subprocess.run([binary],capture_output=True,env=env,timeout=10)
        assert empty.returncode==0 and empty.stdout==b"-1\n" and not empty.stderr,empty
        store=root/"store";store.mkdir();casefile=store/"signed.dsf"
        fixture_env=dict(env,DUR_STORAGE_ROOT=str(store))
        missing=subprocess.run([binary],capture_output=True,env=fixture_env,timeout=10)
        assert missing.returncode==0 and missing.stdout==b"-2\n" and not missing.stderr,missing
        rng=random.Random(48)
        cases=[b"",b"DSF1",bytes(4322)]
        sizes=[0,1,2,31,32,63,64,127,128,255,256,1024,2048,4095,4096]
        sizes.extend(rng.randrange(4097) for _ in range(100))
        for i,n in enumerate(sizes):
            target=rng.randbytes(32);artifact=rng.randbytes(n)
            revision=[0,1,42,MAX][i%4]
            body=manifest(target,revision,artifact);sig=signing_key.sign(DOMAIN+body)
            good=frame(pk,target,revision,body,sig,artifact)
            cases.extend([good,frame(pk,target,0,body,sig,artifact),
                          flip(good,36),flip(good,80),flip(good,128),flip(good,160),
                          frame(other_pk,target,0,body,sig,artifact),
                          frame(pk,target,0,body,other.sign(DOMAIN+body),artifact),
                          frame(pk,target,0,body,signing_key.sign(body),artifact),
                          frame(pk,target,-1,body,sig,artifact),
                          good+b"\x00",good[:-1],flip(good,76)])
            if revision<MAX:cases.append(frame(pk,target,revision+1,body,sig,artifact))
            if n:cases.append(flip(good,len(good)-1))
            # Correctly signed but wrong derived artifact metadata, not trusted as integrity.
            bad_digest=flip(body,52)
            wrong_target=flip(body,4)
            wrong_size=body[:44]+struct.pack("<q",(n+1)%4097)+body[52:]
            for changed in [bad_digest,wrong_target,wrong_size]:
                cases.append(frame(pk,target,0,changed,signing_key.sign(DOMAIN+changed),artifact))
        target=bytes(32);artifact=b"abc";body=manifest(target,42,artifact)
        for rev in [MIN,-1]:
            changed=body[:36]+struct.pack("<q",rev)+body[44:]
            cases.append(frame(pk,target,0,changed,signing_key.sign(DOMAIN+changed),artifact))
        for size in [MIN,-1,4097,MAX]:
            changed=body[:44]+struct.pack("<q",size)+body[52:]
            cases.append(frame(pk,target,0,changed,signing_key.sign(DOMAIN+changed),artifact))
        artifact=bytes(4097);body=manifest(target,42,artifact)
        cases.append(frame(pk,target,0,body,signing_key.sign(DOMAIN+body),artifact))
        counts={"match":0,"mismatch":0,"manifest":0,"revision":0,"size":0,"frame":0}
        for data in cases:
            casefile.write_bytes(data);expected=oracle(data)
            actual=subprocess.run([binary],capture_output=True,env=fixture_env,timeout=10)
            assert actual.returncode==0 and actual.stdout==expected and not actual.stderr,(data[:224].hex(),expected,actual)
            assert casefile.read_bytes()==data
            if expected==b"MATCH\n0\n":counts["match"]+=1
            elif expected==b"MISMATCH\n0\n":counts["mismatch"]+=1
            else:counts[{err(91):"manifest",err(92):"revision",err(93):"size",err(94):"frame"}[expected]]+=1
        print(json.dumps({"profile":"native-dur-next-signed-manifest","compiler_sha256":sha(compiler),"native_sha256":sha(binary),"source_sha256":{f.name:sha(f) for f in source.glob("*.dur")},"cases":len(cases),"counts":counts,"authority_and_pure_checks":3,"rfc8032_public_vector_checked":True,"passed":True},sort_keys=True,indent=2))
if __name__=="__main__":main()
