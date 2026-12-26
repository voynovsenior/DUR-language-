#!/usr/bin/env python3
"""Independent canonical byte-percent codec oracle using Python standard library."""
import argparse,hashlib,json,os,random,subprocess,tempfile
from pathlib import Path
from urllib.parse import quote_from_bytes,unquote_to_bytes
H=lambda b:hashlib.sha256(b).hexdigest()
def encode(b):return quote_from_bytes(b,safe='').encode()
def value(b):return b'VALUE '+b.hex().encode()+b'\n0\n'
def err(n):return f'ERR {n}\n0\n'.encode()
def frame(mode,b):return b'DPC1'+bytes([mode])+b
def oracle(data):
    if not 5<=len(data)<=774 or not data.startswith(b'DPC1') or data[4] not in (1,2):return err(195)
    mode,b=data[4],data[5:]
    if mode==1:return err(193) if len(b)>256 else value(encode(b))
    if len(b)>768:return err(193)
    raw=unquote_to_bytes(b)
    if encode(raw)!=b:return err(194)
    return err(193) if len(raw)>256 else value(raw)
if __name__=='__main__':
    assert __debug__
    p=argparse.ArgumentParser();p.add_argument('compiler',type=Path);p.add_argument('--source-dir',type=Path,default=Path(__file__).resolve().parents[3]/'examples/genesis/serialization');a=p.parse_args()
    compiler=a.compiler.resolve(strict=True);src=a.source_dir.resolve(strict=True)
    env=os.environ.copy();env.pop('DUR_STORAGE_ROOT',None);env.pop('DUR_NET_ADDR',None)
    with tempfile.TemporaryDirectory(prefix='dur-percent-') as td:
        root=Path(td);store=root/'store';store.mkdir();case=store/'percent.dpc';binary=root/('percent.exe' if os.name=='nt' else 'percent')
        subprocess.run([compiler,'check',src/'percent_demo.dur'],check=True,env=env,timeout=60,capture_output=True)
        subprocess.run([compiler,'build',src/'percent_demo.dur',binary],check=True,env=env,timeout=240,capture_output=True)
        def run(e):
            r=subprocess.run([binary],capture_output=True,env=e,timeout=10);assert r.returncode==0 and not r.stderr,r;return r.stdout
        assert run(env)==b'-1\n';tenv=dict(env,DUR_STORAGE_ROOT=str(store));assert run(tenv)==b'-2\n'
        counts={}
        def test(data):
            expected=oracle(data);case.write_bytes(data);actual=run(tenv);assert actual==expected,(data,expected,actual);assert case.read_bytes()==data;k=expected.splitlines()[0].decode() if expected.startswith(b'ERR') else ('encode' if data[4]==1 else 'decode');counts[k if k.startswith('ERR') else k]=counts.get(k if k.startswith('ERR') else k,0)+1
        def roundtrip(b):test(frame(1,b));test(frame(2,encode(b)))
        for b in [b'',b'abc-._~',b'hello world',b'+',b'%',bytes(range(256)),bytes(256),b'a'*256,'Привет'.encode()]:roundtrip(b)
        for i in range(256):roundtrip(bytes([i]))
        rng=random.Random(83)
        for _ in range(200):roundtrip(rng.randbytes(rng.randrange(257)))
        for bad in [b'%',b'%0',b'%GG',b'%a1',b'%1a',b'%ff',b'%41',b'%7E',b'raw space',b'raw+',b'raw/',b'\xff',b'%',b'%2',b'%2z',b'%20%',b'%2F%41']:test(frame(2,bad))
        for b in b'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~':test(frame(2,f'%{b:02X}'.encode()))
        for mode,bad in [(1,b'a'*257),(1,bytes(257)),(2,b'a'*257),(2,b'%00'*257),(2,b'a'*769)]:test(frame(mode,bad))
        for bad in [b'',b'DPC1',b'NONE\x01',frame(3,b''),frame(1,b'a'*770)]:test(bad)
        print(json.dumps({'profile':'native-dur-next-canonical-percent-codec','compiler_sha256':H(compiler.read_bytes()),'native_sha256':H(binary.read_bytes()),'source_sha256':{n:H((src/n).read_bytes()) for n in ('percent_codec.dur','percent_demo.dur')},'cases':sum(counts.values()),'counts':counts,'authority_checks':2,'passed':True},indent=2,sort_keys=True))
