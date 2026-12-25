#!/usr/bin/env python3
"""Independent Python strict incremental UTF-8 codec and JSON string oracle."""
import argparse, codecs, hashlib, json, os, random, struct, subprocess, tempfile
from pathlib import Path
MIN=-(1<<63);MAX=(1<<63)-1

def H(b):return hashlib.sha256(b).hexdigest()
def err(n):return f'ERR {n}\n0\n'.encode()
def frame(m,p):return b'DUT1'+bytes([m])+p
def decode(payload):
    if len(payload)>256:raise ValueError(130)
    codec=codecs.getincrementaldecoder('utf-8')(errors='strict');out=[]
    try:
        for b in payload:
            out.extend(codec.decode(bytes([b]),final=False))
            if len(out)>64:raise ValueError(130)
        out.extend(codec.decode(b'',final=True))
        if len(out)>64:raise ValueError(130)
    except UnicodeDecodeError:raise ValueError(131)
    return ''.join(out)
def oracle(data):
    if not 5<=len(data)<=525 or data[:4]!=b'DUT1':return err(133)
    m=data[4];payload=data[5:]
    try:
        if m==1:
            text=decode(payload);lines=[f'SCALARS {len(text)}',*[str(ord(c)) for c in text],'0',''];return '\n'.join(lines).encode()
        if m==2:
            if len(payload)%8:return err(133)
            if len(payload)//8>64:return err(130)
            scalars=struct.unpack(f'<{len(payload)//8}q',payload)
            if any(not 0<=x<=0x10ffff or 0xd800<=x<=0xdfff for x in scalars):return err(132)
            out=''.join(map(chr,scalars)).encode('utf-8','strict');return b'UTF8 '+out.hex().encode()+b'\n0\n'
        if m==3:
            text=decode(payload);out=json.dumps(text,ensure_ascii=True).encode('ascii');assert json.loads(out)==text;return b'JSON '+out.hex().encode()+b'\n0\n'
        return err(133)
    except ValueError as ex:return err(ex.args[0])
def main():
    assert __debug__
    p=argparse.ArgumentParser();p.add_argument('compiler',type=Path);p.add_argument('--source-dir',type=Path,default=Path(__file__).resolve().parents[3]/'examples/genesis/text');args=p.parse_args();compiler=args.compiler.resolve(strict=True);src=args.source_dir.resolve(strict=True)
    env=os.environ.copy();env.pop('DUR_STORAGE_ROOT',None);env.pop('DUR_NET_ADDR',None)
    with tempfile.TemporaryDirectory(prefix='dur-utf8-') as td:
        root=Path(td);store=root/'store';store.mkdir();case=store/'text.dut';suffix='.exe' if os.name=='nt' else '';binary=root/('text'+suffix)
        subprocess.run([compiler,'check',src/'utf8_json_demo.dur'],check=True,env=env,timeout=60)
        subprocess.run([compiler,'build',src/'utf8_json_demo.dur',binary],check=True,env=env,timeout=240)
        def run(e):
            c=subprocess.run([binary],check=True,capture_output=True,env=e,timeout=10);assert not c.stderr,c;return c.stdout
        assert run(env)==b'-1\n';tenv=dict(env,DUR_STORAGE_ROOT=str(store));assert run(tenv)==b'-2\n';counts={};roundtrips=0
        def test(data):
            expected=oracle(data);case.write_bytes(data);actual=run(tenv);assert actual==expected,(data.hex(),expected,actual);assert case.read_bytes()==data;k=actual.splitlines()[0].decode() if actual.startswith(b'ERR') else actual.split(b' ',1)[0].decode();counts[k]=counts.get(k,0)+1;return actual
        def pack(vals):return b''.join(struct.pack('<q',x) for x in vals)
        def roundtrip(text):
            nonlocal roundtrips
            raw=text.encode('utf-8');out=test(frame(1,raw));vals=list(map(int,out.splitlines()[1:-1]));assert vals==list(map(ord,text));out=test(frame(2,pack(vals)));assert bytes.fromhex(out.splitlines()[0][5:].decode())==raw;out=test(frame(3,raw));assert json.loads(bytes.fromhex(out.splitlines()[0][5:].decode()))==text;roundtrips+=1
        rng=random.Random(61)
        for x in list(range(256))+[0x7ff,0x800,0xd7ff,0xe000,0xffff,0x10000,0x10ffff,0xfdd0,0xfffe,0x1f642,0x2028,0x2029,0x1f1f7,0x1f1fa]:roundtrip(chr(x))
        for text in ['', 'Привет, мир!', 'e\u0301 / é', '日本語', '👩\u200d💻', '"\\/\t\n\x00', 'a'*64,chr(0x10ffff)*64]:roundtrip(text)
        for _ in range(220):
            vals=[]
            for i in range(rng.randrange(65)):
                x=rng.randrange(0x110000)
                if 0xd800<=x<=0xdfff:x=0xfffd
                vals.append(x)
            roundtrip(''.join(map(chr,vals)))
        for raw in [bytes([x]) for x in range(128,256)]+[b'\xc0\x80',b'\xc1\xbf',b'\xe0\x80\x80',b'\xf0\x80\x80\x80',b'\xed\xa0\x80',b'\xed\xbf\xbf',b'\xf4\x90\x80\x80',b'\xf5\x80\x80\x80',b'\xc2A',b'\xe2\x82',b'\xf0\x9f\x92',b'abc\xff',b'a'*65,b'a'*65+b'\xff',b'a'*64+b'\xff',b'x'*257]+[rng.randbytes(rng.randrange(1,65)) for _ in range(300)]:
            test(frame(1,raw));test(frame(3,raw))
        for x in [MIN,-1,0xd800,0xdbff,0xdc00,0xdfff,0x110000,MAX]:test(frame(2,pack([65,x])))
        for raw in [b'',b'DUT1',bytes(526),b'NOPE\x01',frame(4,b''),frame(2,b'\0'),frame(2,pack([0]*65))]:test(raw)
        print(json.dumps({'profile':'native-dur-next-strict-utf8-json-string','compiler_sha256':H(compiler.read_bytes()),'native_sha256':H(binary.read_bytes()),'source_sha256':{n:H((src/n).read_bytes()) for n in ('utf8_json.dur','utf8_json_demo.dur')},'cases':sum(counts.values()),'counts':counts,'actual_roundtrip_strings':roundtrips,'authority_checks':2,'passed':True},indent=2,sort_keys=True))
if __name__=='__main__':main()
