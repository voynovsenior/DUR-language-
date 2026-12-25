#!/usr/bin/env python3
"""Independent Python hmac/hashlib and RFC4231 public HMAC-SHA256 vectors."""
import argparse, hashlib, hmac, json, os, random, struct, subprocess, tempfile
from pathlib import Path

def H(b):return hashlib.sha256(b).hexdigest()
def err(n):return f'ERR {n}\n0\n'.encode()
def mac(k,m):return hmac.digest(k,m,'sha256')
def frame(mode,key,message,expected=b''):return b'DHM1'+bytes([mode])+struct.pack('<q',len(key))+key+expected+message
def oracle(data):
    if not 13<=len(data)<=1327 or data[:4]!=b'DHM1':return err(193)
    m=data[4];n=struct.unpack_from('<q',data,5)[0]
    if not 0<=n<=256:return err(190)
    if m==1:
        if len(data)<13+n:return err(193)
        k=data[13:13+n];msg=data[13+n:]
        if len(msg)>1024:return err(191)
        return b'TAG '+mac(k,msg).hex().encode()+b'\n0\n'
    if m==2:
        if len(data)<45+n:return err(193)
        k=data[13:13+n];expected=data[13+n:45+n];msg=data[45+n:]
        if len(msg)>1024:return err(191)
        return b'MATCH\n0\n' if hmac.compare_digest(expected,mac(k,msg)) else b'MISMATCH\n0\n'
    return err(193)
def flip(x,i):return x[:i]+bytes([x[i]^1])+x[i+1:]
def main():
    assert __debug__
    p=argparse.ArgumentParser();p.add_argument('compiler',type=Path);p.add_argument('--source-dir',type=Path,default=Path(__file__).resolve().parents[3]/'examples/genesis/integrity_sdk');args=p.parse_args();compiler=args.compiler.resolve(strict=True);src=args.source_dir.resolve(strict=True)
    env=os.environ.copy();env.pop('DUR_STORAGE_ROOT',None);env.pop('DUR_NET_ADDR',None)
    vectors=[(b'\x0b'*20,b'Hi There','b0344c61d8db38535ca8afceaf0bf12b881dc200c9833da726e9376c2e32cff7'),(b'Jefe',b'what do ya want for nothing?','5bdcc146bf60754e6a042426089575c75a003f089d2739839dec58b964ec3843'),(b'\xaa'*20,b'\xdd'*50,'773ea91e36800e46854db8ebd09181a72959098b3ef8c122d9635514ced565fe'),(bytes(range(1,26)),b'\xcd'*50,'82558a389a443c0ea4cc819899f2083a85f0faa3e578f8077a2e3ff46729665b'),(b'\x0c'*20,b'Test With Truncation','a3b6167473100ee06e0c796c2955552b'),(b'\xaa'*131,b'Test Using Larger Than Block-Size Key - Hash Key First','60e431591ee0b67f0d8a26aacbf5b77f8e0bc6213728c5140546040f0ee37f54'),(b'\xaa'*131,b'This is a test using a larger than block-size key and a larger than block-size data. The key needs to be hashed before being used by the HMAC algorithm.','9b09ffa71b942fcb27635fbcd5b0e944bfdc63644f0713938a7f51535c3a35e2')]
    for key,msg,known in vectors:assert mac(key,msg).hex().startswith(known),(key,msg,known,mac(key,msg).hex())
    with tempfile.TemporaryDirectory(prefix='dur-hmac-') as td:
        root=Path(td);store=root/'store';store.mkdir();case=store/'hmac.dhm';suffix='.exe' if os.name=='nt' else '';binary=root/('hmac'+suffix);checks=root/('checks'+suffix)
        for name,out in [('hmac_demo.dur',binary),('hmac_checks.dur',checks)]:
            subprocess.run([compiler,'check',src/name],check=True,env=env,timeout=60)
            subprocess.run([compiler,'build',src/name,out],check=True,env=env,timeout=240)
        c=subprocess.run([checks],check=True,capture_output=True,env=env,timeout=10);assert not c.stderr and c.stdout==b'42\n',c
        def run(e):
            c=subprocess.run([binary],capture_output=True,env=e,timeout=10);assert c.returncode==0 and not c.stderr,c;return c.stdout
        assert run(env)==b'-1\n';tenv=dict(env,DUR_STORAGE_ROOT=str(store));assert run(tenv)==b'-2\n';counts={};roundtrips=0
        def test(data):
            expected=oracle(data);case.write_bytes(data);actual=run(tenv);assert actual==expected,(data.hex(),expected,actual);assert case.read_bytes()==data;k=actual.splitlines()[0].decode() if actual.startswith(b'ERR') else actual.split(b' ',1)[0].decode().strip();counts[k]=counts.get(k,0)+1;return actual
        def roundtrip(key,msg):
            nonlocal roundtrips
            out=test(frame(1,key,msg));tag=bytes.fromhex(out.splitlines()[0][4:].decode());assert test(frame(2,key,msg,tag))==b'MATCH\n0\n';roundtrips+=1
            test(frame(2,key,msg,flip(tag,0)));test(frame(2,key,msg,flip(tag,31)))
            if key:test(frame(2,flip(key,0),msg,tag))
            if msg:test(frame(2,key,flip(msg,len(msg)-1),tag))
        for k,m,known in vectors:roundtrip(k,m)
        rng=random.Random(71)
        for n in [0,1,16,20,31,32,63,64,65,127,128,131,255,256]:
            for size in [0,1,31,32,63,64,65,127,128,255,256,1023,1024]:roundtrip(rng.randbytes(n),rng.randbytes(size))
        for _ in range(120):roundtrip(rng.randbytes(rng.randrange(257)),rng.randbytes(rng.randrange(1025)))
        for bad in [b'',b'DHM1',b'NOPE'+bytes(9),bytes(1328),frame(3,b'',b''),frame(1,bytes(257),b''),frame(1,b'',bytes(1025)),frame(2,b'',bytes(1025),bytes(32)),b'DHM1\x01'+struct.pack('<q',-1),b'DHM1\x01'+struct.pack('<q',2**63-1),b'DHM1\x01'+struct.pack('<q',1),frame(2,b'',b'',bytes(31))]:test(bad)
        print(json.dumps({'profile':'native-dur-next-hmac-sha256','compiler_sha256':H(compiler.read_bytes()),'native_sha256':H(binary.read_bytes()),'source_sha256':{n:H((src/n).read_bytes()) for n in ('hmac_sha256.dur','hmac_demo.dur','hmac_checks.dur')},'cases':sum(counts.values()),'counts':counts,'actual_tag_roundtrips':roundtrips,'direct_api_and_authority_checks':3,'rfc4231_full_vectors':6,'rfc4231_truncation_prefix_vectors':1,'passed':True},indent=2,sort_keys=True))
if __name__=='__main__':main()
