#!/usr/bin/env python3
"""Independent Python mapping, strict JSON and canonical projection reference."""
import argparse, json, os, random, re, struct, subprocess, tempfile
from pathlib import Path
from tagged_record_oracle import H, err, encode, decode, le, MIN, MAX

def frame(m,p):return b'DTJ1'+bytes([m])+p
def exported(fields):
    obj={}
    for id,(tag,p) in fields.items():
        if tag==1:obj[f'i64.{id}']=struct.unpack('<q',p)[0]
        elif tag==2:obj[f'bool.{id}']=p[0]
        elif tag==3:obj[f'bytes.{id}']=p.hex()
        else:obj[f'utf8.{id}']=p.decode('utf-8','strict')
    return json.dumps(obj,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode('utf-8')
def no_duplicates(pairs):
    out={}
    for k,v in pairs:
        if k in out:raise ValueError('duplicate key')
        out[k]=v
    return out
def bad_constant(v):raise ValueError('not JSON')
def oracle(b):
    if not 5<=len(b)<=4101 or b[:4]!=b'DTJ1':return err(152)
    m=b[4];payload=b[5:]
    if m==1:
        try:fields=decode(payload)
        except ValueError:return err(140)
        return b'JSON '+exported(fields).hex().encode()+b'\n0\n'
    if m!=2:return err(152)
    if not 2<=len(payload)<=4096:return err(150)
    try:obj=json.loads(payload.decode('utf-8','strict'),object_pairs_hook=no_duplicates,parse_constant=bad_constant)
    except (UnicodeDecodeError,ValueError):return err(150)
    if not isinstance(obj,dict):return err(151)
    fields={}
    for id in range(1,256):
        for tag,prefix in enumerate(('i64','bool','bytes','utf8'),1):
            v=obj.get(f'{prefix}.{id}')
            if tag<=2:
                if type(v) is not int or not MIN<=v<=MAX:continue
                if tag==1:p=le(v)
                else:
                    if v not in (0,1):return err(151)
                    p=bytes([v])
            else:
                if not isinstance(v,str):continue
                if tag==3:
                    if not re.fullmatch(r'(?:[0-9a-fA-F]{2})*',v):return err(151)
                    p=bytes.fromhex(v)
                else:
                    try:p=v.encode('utf-8','strict')
                    except UnicodeEncodeError:return err(150)
            if id<=max(fields,default=0):return err(141)
            if len(p)>64:return err(142)
            if len(fields)==8:return err(143)
            fields[id]=(tag,p)
    if exported(fields)!=payload:return err(151)
    return b'RECORD '+encode(fields).hex().encode()+b'\n0\n'
def main():
    assert __debug__
    p=argparse.ArgumentParser();p.add_argument('compiler',type=Path);p.add_argument('--source-dir',type=Path,default=Path(__file__).resolve().parents[3]/'examples/genesis/serialization');args=p.parse_args();compiler=args.compiler.resolve(strict=True);src=args.source_dir.resolve(strict=True)
    env=os.environ.copy();env.pop('DUR_STORAGE_ROOT',None);env.pop('DUR_NET_ADDR',None)
    with tempfile.TemporaryDirectory(prefix='dur-tagged-json-') as td:
        root=Path(td);store=root/'store';store.mkdir();case=store/'record.dtj';suffix='.exe' if os.name=='nt' else '';binary=root/('record'+suffix)
        subprocess.run([compiler,'check',src/'tagged_json_demo.dur'],check=True,env=env,timeout=60)
        subprocess.run([compiler,'build',src/'tagged_json_demo.dur',binary],check=True,env=env,timeout=240)
        def run(e):
            c=subprocess.run([binary],capture_output=True,env=e,timeout=10);assert c.returncode==0 and not c.stderr,c;return c.stdout
        assert run(env)==b'-1\n';tenv=dict(env,DUR_STORAGE_ROOT=str(store));assert run(tenv)==b'-2\n';counts={};roundtrips=0
        def test(data):
            expected=oracle(data);case.write_bytes(data);actual=run(tenv);assert actual==expected,(data.hex(),expected,actual);assert case.read_bytes()==data;k=actual.splitlines()[0].decode() if actual.startswith(b'ERR') else actual.split(b' ',1)[0].decode();counts[k]=counts.get(k,0)+1;return actual
        def result(out):return bytes.fromhex(out.splitlines()[0].split(b' ',1)[1].decode())
        def roundtrip(fields):
            nonlocal roundtrips
            wire=encode(fields);js=result(test(frame(1,wire)));assert js==exported(fields);got=result(test(frame(2,js)));assert got==wire;roundtrips+=1
            test(frame(2,b' '+js));test(frame(2,js+b'\n'))
        rng=random.Random(63)
        roundtrip({})
        for id in [1,9,10,99,100,254,255]:
            for tag,p in [(1,le(MIN)),(1,le(MAX)),(2,b'\0'),(2,b'\1'),(3,b''),(3,bytes(range(64))),(4,b''),(4,'Привет🙂'.encode()),(4,bytes(range(32))),(4,b'"\\/\x7f')]:roundtrip({id:(tag,p)})
        for _ in range(150):
            fields={}
            for id in sorted(rng.sample(range(1,256),rng.randrange(9))):
                tag=rng.randrange(1,5)
                if tag==1:p=le(rng.choice([MIN,MAX,0,rng.randrange(-1000,1001)]))
                elif tag==2:p=bytes([rng.randrange(2)])
                elif tag==3:p=rng.randbytes(rng.randrange(65))
                else:p=rng.choice(['','Привет','🙂','e\u0301','\x00','a'*64]).encode()
                fields[id]=(tag,p)
            roundtrip(fields)
        roundtrip({i:(4,bytes([0])*64) for i in range(1,9)})
        for js in [b'',b' ',b'[]',b'null',b'42',b'{',b'{"i64.1":1,"i64.1":2}',b'{"i64.1":1,"i64.\\u0031":2}',b'{"i64.1":true}',b'{"bool.1":true}',b'{"bool.1":2}',b'{"bytes.1":"AB"}',b'{"bytes.1":"a"}',b'{"bytes.1":"00 11"}',b'{"bytes.1":"zz"}',b'{"utf8.1":"\\u0061"}',b'{"i64.01":1}',b'{"i64.0":1}',b'{"i64.256":1}',b'{"i64.1":1,"bool.1":1}',b'{"i64.1":1,"unknown":0}',b'{"i64.1":1.0}',b'{"i64.1":-0}',b'{"i64.1":9223372036854775808}',b'{"i64.1":NaN}',b'{"utf8.1":"\xff"}',b'{"utf8.1":"'+b'a'*65+b'"}',b'{"bytes.1":"'+b'00'*65+b'"}',json.dumps({f'i64.{i}':i for i in range(1,10)},sort_keys=True,separators=(',',':')).encode(),b'x'*4097]:test(frame(2,js))
        for invalid in [b'',b'DTR1\0\0',b'DTR1\x09',b'DTR1\x01\x01\x02\x01\x02',b'DTR1\x01\x01\x04\x01\xff']:test(frame(1,invalid))
        for invalid in [b'',b'DTJ1',bytes(4102),b'NOPE\x01',frame(3,b'')]:test(invalid)
        print(json.dumps({'profile':'native-dur-next-canonical-tagged-json-bridge','compiler_sha256':H(compiler.read_bytes()),'native_sha256':H(binary.read_bytes()),'source_sha256':{n:H((src/n).read_bytes()) for n in ('tagged_record.dur','tagged_json.dur','tagged_json_demo.dur')},'cases':sum(counts.values()),'counts':counts,'actual_roundtrips':roundtrips,'authority_checks':2,'passed':True},indent=2,sort_keys=True))
if __name__=='__main__':main()
