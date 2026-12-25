#!/usr/bin/env python3
"""Independent Python Base64 codec with canonical re-encoding checks."""
import argparse, base64, binascii, hashlib, json, os, random, re, subprocess, tempfile
from pathlib import Path

def H(b):return hashlib.sha256(b).hexdigest()
def err(n):return f'ERR {n}\n0\n'.encode()
def frame(m,p):return b'DB61'+bytes([m])+p
def oracle(data):
    if not 5<=len(data)<=350 or data[:4]!=b'DB61':return err(162)
    m=data[4];p=data[5:]
    if m in (1,3):
        if len(p)>256:return err(160)
        z=base64.b64encode(p) if m==1 else base64.urlsafe_b64encode(p).rstrip(b'=');return b'ENCODED '+z.hex().encode()+b'\n0\n'
    if m not in (2,4):return err(162)
    if len(p)>(344 if m==2 else 342):return err(160)
    if m==2:
        if len(p)%4:return err(161)
        pad=2 if p.endswith(b'==') else 1 if p.endswith(b'=') else 0;body=p[:-pad] if pad else p
    else:body=p
    n=len(body)
    if n%4==1:return err(161)
    if n//4*3+max(0,n%4-1)>256:return err(160)
    try:
        if m==2:
            if not re.fullmatch(rb'[A-Za-z0-9+/]*={0,2}',p):return err(161)
            z=base64.b64decode(p,validate=True)
            if base64.b64encode(z)!=p:return err(161)
        else:
            if not re.fullmatch(rb'[A-Za-z0-9_-]*',p):return err(161)
            z=base64.b64decode(p+b'='*((-len(p))%4),altchars=b'-_',validate=True)
            if base64.urlsafe_b64encode(z).rstrip(b'=')!=p:return err(161)
        return b'DECODED '+z.hex().encode()+b'\n0\n'
    except (ValueError,binascii.Error):return err(161)
def main():
    assert __debug__
    p=argparse.ArgumentParser();p.add_argument('compiler',type=Path);p.add_argument('--source-dir',type=Path,default=Path(__file__).resolve().parents[3]/'examples/genesis/serialization');args=p.parse_args();compiler=args.compiler.resolve(strict=True);src=args.source_dir.resolve(strict=True)
    env=os.environ.copy();env.pop('DUR_STORAGE_ROOT',None);env.pop('DUR_NET_ADDR',None)
    with tempfile.TemporaryDirectory(prefix='dur-base64-') as td:
        root=Path(td);store=root/'store';store.mkdir();case=store/'base64.db6';suffix='.exe' if os.name=='nt' else '';binary=root/('codec'+suffix)
        subprocess.run([compiler,'check',src/'base64_demo.dur'],check=True,env=env,timeout=60)
        subprocess.run([compiler,'build',src/'base64_demo.dur',binary],check=True,env=env,timeout=240)
        def run(e):
            c=subprocess.run([binary],capture_output=True,env=e,timeout=10);assert c.returncode==0 and not c.stderr,c;return c.stdout
        assert run(env)==b'-1\n';tenv=dict(env,DUR_STORAGE_ROOT=str(store));assert run(tenv)==b'-2\n';counts={};roundtrips=0
        def test(data):
            expected=oracle(data);case.write_bytes(data);actual=run(tenv);assert actual==expected,(data.hex(),expected,actual);assert case.read_bytes()==data;k=actual.splitlines()[0].decode() if actual.startswith(b'ERR') else ('STANDARD_' if data[4]<=2 else 'URL_')+actual.split(b' ',1)[0].decode();counts[k]=counts.get(k,0)+1;return actual
        def payload(out):return bytes.fromhex(out.splitlines()[0].split(b' ',1)[1].decode())
        def roundtrip(raw):
            nonlocal roundtrips
            for enc,dec in [(1,2),(3,4)]:
                out=payload(test(frame(enc,raw)));assert payload(test(frame(dec,out)))==raw;roundtrips+=1
        rfc=[(b'',b''),(b'f',b'Zg=='),(b'fo',b'Zm8='),(b'foo',b'Zm9v'),(b'foob',b'Zm9vYg=='),(b'fooba',b'Zm9vYmE='),(b'foobar',b'Zm9vYmFy')]
        for raw,encoded in rfc:
            assert base64.b64encode(raw)==encoded;roundtrip(raw)
        rng=random.Random(68)
        for n in range(257):roundtrip(rng.randbytes(n))
        roundtrip(bytes(range(256)));roundtrip(bytes([255])*256)
        for n in range(256):roundtrip(bytes([n]))
        # Every canonical final-bit combination for 1-byte and 2-byte tails,
        # with representative nonzero unused bits; all invalid variants refused.
        alpha=b'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/'
        for a in range(64):
            for b in [1,15,17,31,33,47,49,63]:
                test(frame(2,bytes([alpha[a],alpha[b]])+b'=='));test(frame(4,bytes([alpha[a],alpha[b]]).replace(b'+',b'-').replace(b'/',b'_')))
            for c in [1,2,3,61,62,63]:
                p=bytes([alpha[a],alpha[0],alpha[c]]);test(frame(2,p+b'='));test(frame(4,p.replace(b'+',b'-').replace(b'/',b'_')))
        for raw in [b'=',b'==',b'===',b'====',b'Zg',b'Zg=',b'Zg===',b'Z=g=',b'Zg==\n',b'Zg==\0',b'Z g=',b'Zg==AAAA',b'////',b'____',b'++++',b'----',b'AA-_',b'AA+/',b'\xffAAA',b'AAAA\r\n',b'A'*343,b'A'*344,b'A'*345,b'A'*341,b'A'*342]+[rng.randbytes(rng.randrange(1,65)) for _ in range(120)]:
            test(frame(2,raw));test(frame(4,raw))
        for raw in [b'\0'*257,b'\0'*258,bytes(345)]:test(frame(1,raw));test(frame(3,raw))
        for x in [b'',b'DB61',b'NOPE\x01',bytes(351),frame(5,b'')]:test(x)
        print(json.dumps({'profile':'native-dur-next-canonical-base64','compiler_sha256':H(compiler.read_bytes()),'native_sha256':H(binary.read_bytes()),'source_sha256':{n:H((src/n).read_bytes()) for n in ('base64_codec.dur','base64_demo.dur')},'cases':sum(counts.values()),'counts':counts,'actual_roundtrips':roundtrips,'authority_checks':2,'rfc4648_vectors':len(rfc),'passed':True},indent=2,sort_keys=True))
if __name__=='__main__':main()
