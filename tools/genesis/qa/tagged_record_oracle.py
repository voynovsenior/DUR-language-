#!/usr/bin/env python3
"""Independent Python ordered mapping and strict UTF-8 tagged-record oracle."""
import argparse, hashlib, json, os, random, struct, subprocess, tempfile
from pathlib import Path
MIN=-(1<<63);MAX=(1<<63)-1

def H(b):return hashlib.sha256(b).hexdigest()
def err(n):return f'ERR {n}\n0\n'.encode()
def le(n):return struct.pack('<q',n)
def frame(mode,id=0,tag=0,payload=b'',wire=b''):return b'DTF1'+bytes([mode,id,tag,len(payload)])+payload+wire
def valid(tag,p):
    if tag==1:return len(p)==8
    if tag==2:return p in (b'\0',b'\1')
    if tag==3:return len(p)<=64
    if tag==4:
        try:p.decode('utf-8','strict');return len(p)<=64
        except UnicodeDecodeError:return False
    return False
def encode(fields):return b'DTR1'+bytes([len(fields)])+b''.join(bytes([id,tag,len(p)])+p for id,(tag,p) in fields.items())
def decode(w):
    if not 5<=len(w)<=541 or w[:4]!=b'DTR1' or w[4]>8:raise ValueError
    fields={};at=5;last=0
    for _ in range(w[4]):
        if at+3>len(w):raise ValueError
        id,tag,size=w[at:at+3];at+=3
        if id<=last or size>64 or at+size>len(w):raise ValueError
        p=w[at:at+size];at+=size
        if not valid(tag,p):raise ValueError
        fields[id]=(tag,p);last=id
    if at!=len(w):raise ValueError
    return fields
def oracle(b):
    if not 8<=len(b)<=613 or b[:4]!=b'DTF1':return err(146)
    m,id,tag,size=b[4:8]
    if m==1:
        if len(b)!=8 or id or tag or size:return err(146)
        return b'RECORD '+encode({}).hex().encode()+b'\n0\n'
    if m==2:
        if size>64 or len(b)<8+size:return err(146)
        try:f=decode(b[8+size:])
        except ValueError:return err(140)
        if not 1<=id<=255 or id<=max(f,default=0):return err(141)
        p=b[8:8+size]
        if not valid(tag,p):return err(142)
        if len(f)==8:return err(143)
        f[id]=(tag,p);return b'RECORD '+encode(f).hex().encode()+b'\n0\n'
    if tag or size or m not in (3,4,5,6,7) or (m==7 and id):return err(146)
    try:f=decode(b[8:])
    except ValueError:return err(140)
    if m==7:return f'COUNT {len(f)}\n0\n'.encode()
    if id==0:return err(141)
    if id not in f:return err(144)
    tag,p=f[id]
    if tag!=m-2:return err(145)
    if tag==1:return f'I64 {struct.unpack("<q",p)[0]}\n0\n'.encode()
    if tag==2:return b'BOOL '+(b'true' if p==b'\1' else b'false')+b'\n0\n'
    return (b'BYTES ' if tag==3 else b'UTF8 ')+p.hex().encode()+b'\n0\n'
def main():
    assert __debug__
    p=argparse.ArgumentParser();p.add_argument('compiler',type=Path);p.add_argument('--source-dir',type=Path,default=Path(__file__).resolve().parents[3]/'examples/genesis/serialization');args=p.parse_args();compiler=args.compiler.resolve(strict=True);src=args.source_dir.resolve(strict=True)
    env=os.environ.copy();env.pop('DUR_STORAGE_ROOT',None);env.pop('DUR_NET_ADDR',None)
    with tempfile.TemporaryDirectory(prefix='dur-tagged-') as td:
        root=Path(td);store=root/'store';store.mkdir();case=store/'record.dtf';suffix='.exe' if os.name=='nt' else '';binary=root/('record'+suffix);checks=root/('checks'+suffix)
        for name,out in [('tagged_record_demo.dur',binary),('tagged_record_checks.dur',checks)]:
            subprocess.run([compiler,'check',src/name],check=True,env=env,timeout=60)
            subprocess.run([compiler,'build',src/name,out],check=True,env=env,timeout=240)
        c=subprocess.run([checks],check=True,capture_output=True,env=env,timeout=10);assert not c.stderr and c.stdout==b'42\n',c
        def run(e):
            c=subprocess.run([binary],check=True,capture_output=True,env=e,timeout=10);assert not c.stderr,c;return c.stdout
        assert run(env)==b'-1\n';tenv=dict(env,DUR_STORAGE_ROOT=str(store));assert run(tenv)==b'-2\n';counts={};replay=0
        def test(data):
            expected=oracle(data);case.write_bytes(data);actual=run(tenv);assert actual==expected,(data.hex(),expected,actual);assert case.read_bytes()==data;k=actual.splitlines()[0].decode() if actual.startswith(b'ERR') else actual.split(b' ',1)[0].decode();counts[k]=counts.get(k,0)+1;return actual
        def payload(out):return bytes.fromhex(out.splitlines()[0].split(b' ',1)[1].decode())
        rng=random.Random(62)
        for _ in range(80):
            f={};wire=payload(test(frame(1)));ids=sorted(rng.sample(range(1,255),rng.randrange(1,9)))
            for id in ids:
                tag=rng.randrange(1,5)
                if tag==1:p=le(rng.choice([MIN,MAX,0,rng.randrange(-1000,1001)]))
                elif tag==2:p=bytes([rng.randrange(2)])
                elif tag==3:p=rng.randbytes(rng.randrange(65))
                else:p=rng.choice(['','Привет','🙂','e\u0301','\x00','a'*64]).encode()
                wire=payload(test(frame(2,id,tag,p,wire)));f[id]=(tag,p);assert decode(wire)==f;replay+=1
                test(frame(7,wire=wire));test(frame(tag+2,id,wire=wire));test(frame((tag%4)+3 if tag<4 else 3,id,wire=wire));test(frame(3,255,wire=wire));test(frame(2,id,tag,p,wire))
            if len(f)==8:test(frame(2,255,3,b'',wire))
        for tag,p in [(1,b''),(1,b'\0'*7),(1,b'\0'*9),(2,b''),(2,b'\2'),(2,b'\0\1'),(4,b'\xc0\x80'),(4,b'\xed\xa0\x80'),(4,b'\xff'),(4,b'\xe2\x82'),(0,b''),(5,b'')]:test(frame(2,1,tag,p,encode({})));test(frame(7,wire=b'DTR1\x01'+bytes([1,tag,len(p)])+p))
        for mode in [3,4,5,6]:test(frame(mode,0,wire=encode({})))
        for b in [b'',b'DTF1',bytes(614),b'NOPE'+bytes(4),frame(1,1),frame(7,1,wire=encode({})),frame(8,wire=encode({})),frame(2,1,3,bytes(65),encode({})),frame(7,wire=b''),frame(7,wire=encode({})+b'\0'),frame(7,wire=b'DTR1\x09'),frame(7,wire=b'DTR1\x01\x00\x03\x00'),frame(7,wire=b'DTR1\x02\x02\x03\x00\x01\x03\x00'),frame(7,wire=b'DTR1\x02\x01\x03\x00\x01\x03\x00'),frame(7,wire=b'DTR1\x01\x01\x03\x01'),frame(7,wire=b'DTR1\x01\x01\x03\x41'+bytes(65)),frame(2,0,3,b'',encode({}))]:test(b)
        maxwire=encode({i:(3,bytes(64)) for i in range(1,9)});assert len(maxwire)==541;test(frame(7,wire=maxwire));test(frame(2,255,3,bytes(64),maxwire))
        print(json.dumps({'profile':'native-dur-next-canonical-tagged-record','compiler_sha256':H(compiler.read_bytes()),'native_sha256':H(binary.read_bytes()),'source_sha256':{n:H((src/n).read_bytes()) for n in ('tagged_record.dur','tagged_record_demo.dur','tagged_record_checks.dur')},'cases':sum(counts.values()),'counts':counts,'actual_replayed_appends':replay,'direct_api_and_authority_checks':3,'passed':True},indent=2,sort_keys=True))
if __name__=='__main__':main()
