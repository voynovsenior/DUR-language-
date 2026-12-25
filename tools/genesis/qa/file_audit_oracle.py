#!/usr/bin/env python3
"""Independent Python canonical DFA1 manifest and native filesystem audit oracle."""
import argparse, hashlib, json, os, random, re, struct, subprocess, tempfile
from pathlib import Path

def H(data):return hashlib.sha256(data).hexdigest()
def raw_hash(data):return bytes.fromhex(H(data))
def err(code):return f'ERR {code}\n0\n'.encode()
def key_valid(key):
    if not re.fullmatch(rb'[a-z0-9](?:[a-z0-9_.-]{0,62}[a-z0-9])?',key) or b'..' in key:return False
    return not re.fullmatch(rb'(?:con|prn|aux|nul|com[0-9]|lpt[0-9])',key.partition(b'.')[0])

def encode(rows):
    return b'DFA1'+bytes([len(rows)])+b''.join(bytes([len(key)])+key+struct.pack('<q',size)+pin for key,size,pin in rows)
def row(key,data):return key,len(data),raw_hash(data)
class Invalid(Exception):pass
def fail(code):raise Invalid(code)
def parse(data):
    if not 47<=len(data)<=845 or data[:4]!=b'DFA1' or not 1<=data[4]<=8:fail(220)
    pos=5;rows=[]
    for _ in range(data[4]):
        if pos>=len(data):fail(220)
        n=data[pos];pos+=1
        if not 1<=n<=64 or pos+n+40>len(data):fail(220)
        key=data[pos:pos+n]
        if not key_valid(key):fail(221)
        if rows and rows[-1][0]>=key:fail(222)
        size,pin=struct.unpack_from('<q32s',data,pos+n)
        if not 0<=size<=4096:fail(223)
        rows.append((key,size,pin));pos+=n+40
    if pos!=len(data):fail(220)
    return rows

def oracle(data,mode,pin=None,files=None):
    try:
        if mode=='audit' and len(pin)!=32:fail(224)
        rows=parse(data);total=sum(size for _,size,_ in rows)
        if mode=='validate':return f'DECLARED {total}\n0\n'.encode()
        if raw_hash(data)!=pin:fail(225)
        for key,size,expected in rows:
            if key not in files:fail(3)
            actual=files[key]
            if len(actual)!=size:fail(213)
            if raw_hash(actual)!=expected:fail(214)
        return f'AUDITED {total}\n0\n'.encode()
    except Invalid as exc:return err(exc.args[0])

def main():
    assert __debug__
    p=argparse.ArgumentParser();p.add_argument('compiler',type=Path);p.add_argument('--source-dir',type=Path,default=Path(__file__).resolve().parents[3]/'examples/genesis/storage');args=p.parse_args();compiler=args.compiler.resolve(strict=True);src=args.source_dir.resolve(strict=True)
    env=os.environ.copy();env.pop('DUR_STORAGE_ROOT',None);env.pop('DUR_NET_ADDR',None)
    with tempfile.TemporaryDirectory(prefix='dur-file-audit-') as td:
        root=Path(td);store=root/'store';store.mkdir();binary=root/('audit.exe' if os.name=='nt' else 'audit')
        subprocess.run([compiler,'check',src/'file_audit_demo.dur'],check=True,env=env,timeout=60)
        subprocess.run([compiler,'build',src/'file_audit_demo.dur',binary],check=True,env=env,timeout=240)
        tenv=dict(env,DUR_STORAGE_ROOT=str(store));counts={};actual_files=0;actual_bytes=0;files={}
        def run(argv,which):
            c=subprocess.run([binary,*argv],capture_output=True,env=which,timeout=10);assert c.returncode==0 and not c.stderr,(argv,c);return c.stdout
        def test(argv,expected,which=tenv,category=None):
            actual=run(argv,which);assert actual==expected,(argv,expected,actual);k=category or (actual.splitlines()[0].decode() if actual.startswith(b'ERR') else actual.split(b' ',1)[0].decode());counts[k]=counts.get(k,0)+1;return actual
        def validate(data):return test(['validate',data.hex()],oracle(data,'validate'),env)
        def audit(data,pin=None):
            nonlocal actual_files,actual_bytes
            if pin is None:pin=raw_hash(data)
            actual=test(['audit',data.hex(),pin.hex()],oracle(data,'audit',pin,files));
            if actual.startswith(b'AUDITED '):
                rows=parse(data);actual_files+=len(rows);actual_bytes+=sum(x[1] for x in rows)
            return actual
        def set_files(new):
            for k in files.keys()-new.keys():(store/k.decode()).unlink()
            for k,data in new.items():(store/k.decode()).write_bytes(data)
            files.clear();files.update(new)
        def unchanged():
            assert {p.name.encode():p.read_bytes() for p in store.iterdir()}==files
        empty=encode([row(b'a',b'')]);assert len(empty)==47;assert oracle(empty,'validate')==b'DECLARED 0\n0\n';assert oracle(empty,'audit',raw_hash(empty),{b'a':b''})==b'AUDITED 0\n0\n'
        test(['audit',empty.hex(),raw_hash(empty).hex()],err(2),env,'AUTHORITY_DISABLED')
        for argv in ([],['validate'],['validate','zz'],['audit','zz','00'],['audit',empty.hex(),'zz'],['bad',empty.hex()],['validate',empty.hex(),'extra']):test(argv,err(226),category='ERR 226')
        validate(empty);audit(empty);audit(empty,bytes(32));audit(empty,b'');set_files({b'a':b''});audit(empty);unchanged()
        # Explicit malformed framing and metadata, including full validation before first read.
        hi=raw_hash(b'');bad=[(b'',220),(empty[:-1],220),(empty+b'\0',220),(b'NOPE'+empty[4:],220),(b'DFA1\0'+empty[5:],220),(b'DFA1\x09'+empty[5:],220),(b'DFA1\x01\0'+empty[6:],220),(encode([row(b'a'*65,b'')]),220),(encode([row(b'../outside',b'')]),221),(encode([row(b'a/b',b'')]),221),(encode([row(b'con.txt',b'')]),221),(encode([row(b'\xff',b'')]),221),(encode([row(b'A',b'')]),221),(encode([row(b'a',b''),row(b'a',b'')]),222),(encode([row(b'b',b''),row(b'a',b'')]),222),(encode([(b'a',-1,hi)]),223),(encode([(b'a',4097,hi)]),223),(encode([(b'a',2**63-1,hi)]),223),(encode([(b'a',-2**63,hi)]),223),(encode([row(b'missing',b''),(b'z',-1,hi)]),223),(encode([row(b'missing',b''),row(b'missing',b'')]),222)]
        set_files({})
        for data,code in bad:
            assert oracle(data,'validate')==err(code),(data.hex(),code,oracle(data,'validate'));validate(data);audit(data)
        rng=random.Random(74)
        for count in range(1,9):
            for size in (0,1,63,64,255,1024,4096):
                new={('a'+str(i)+'x'*62).encode():rng.randbytes(size) for i in range(count)}
                set_files(new);data=encode([row(k,v) for k,v in sorted(new.items())]);validate(data);audit(data);unchanged()
                if count==8 and size==4096:assert len(data)==845 and oracle(data,'audit',raw_hash(data),new)==b'AUDITED 32768\n0\n'
        for _ in range(150):
            count=rng.randrange(1,9);new={('k'+str(i)+'-'+rng.randbytes(5).hex()).encode():rng.randbytes(rng.randrange(4097)) for i in range(count)}
            set_files(new);rows=[row(k,v) for k,v in sorted(new.items())];data=encode(rows);validate(data);audit(data);unchanged()
            key=rows[-1][0];original=files[key];path=store/key.decode();pin=raw_hash(data);wrong=bytes([pin[0]^1])+pin[1:];audit(data,wrong);audit(data,b'\0'*31);audit(data,pin+b'\0')
            # Later file missing or modified, earlier verified entries must not yield partial success.
            path.unlink();del files[key];assert audit(data)==err(3);files[key]=original;path.write_bytes(original)
            changed=original[:-1]+bytes([original[-1]^1]) if original else b'X';path.write_bytes(changed);files[key]=changed;assert audit(data)==err(214 if original else 213)
            path.write_bytes(original+b'X');files[key]=original+b'X';assert audit(data)==err(213);path.write_bytes(original);files[key]=original
            # Random corruptions of the manifest with original trusted pin and independent fresh pin.
            i=rng.randrange(len(data));mut=data[:i]+bytes([data[i]^1])+data[i+1:];validate(mut);audit(mut,pin);audit(mut)
            cut=data[:rng.randrange(len(data))];validate(cut);audit(cut);unchanged()
        set_files({})
        for _ in range(100):
            data=rng.randbytes(rng.randrange(846));validate(data);audit(data)
        unchanged()
        print(json.dumps({'profile':'native-dur-next-canonical-file-audit','compiler_sha256':H(compiler.read_bytes()),'native_sha256':H(binary.read_bytes()),'source_sha256':{n:H((src/n).read_bytes()) for n in ('file_audit.dur','file_audit_demo.dur','pinned_read.dur')},'cases':sum(counts.values()),'counts':counts,'actual_verified_file_observations':actual_files,'actual_verified_payload_bytes':actual_bytes,'passed':True},indent=2,sort_keys=True))
if __name__=='__main__':main()
