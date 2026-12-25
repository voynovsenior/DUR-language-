#!/usr/bin/env python3
"""Independent Python grammar/hash oracle and real temporary filesystem fixtures."""
import argparse, hashlib, json, os, random, re, subprocess, tempfile
from pathlib import Path

def H(data):return hashlib.sha256(data).hexdigest()
def err(code):return f'ERR {code}\n0\n'.encode()
def valid(key):
    if not re.fullmatch(r'[a-z0-9](?:[a-z0-9_.-]{0,62}[a-z0-9])?',key,re.ASCII) or '..' in key:return False
    stem=key.partition('.')[0]
    return not re.fullmatch(r'(?:con|prn|aux|nul|com[0-9]|lpt[0-9])',stem,re.ASCII)

def expected_read(key,size,pin,data=None,host_error=None):
    if not valid(key):return err(210)
    if not 0<=size<=4096:return err(211)
    if len(pin)!=32:return err(212)
    if host_error is not None:return err(host_error)
    if data is None:return err(3)
    if len(data)!=size:return err(213)
    if bytes.fromhex(H(data))!=pin:return err(214)
    return b'DATA '+data.hex().encode()+b'\n0\n'

def main():
    assert __debug__
    p=argparse.ArgumentParser();p.add_argument('compiler',type=Path);p.add_argument('--source-dir',type=Path,default=Path(__file__).resolve().parents[3]/'examples/genesis/storage');args=p.parse_args();compiler=args.compiler.resolve(strict=True);src=args.source_dir.resolve(strict=True)
    env=os.environ.copy();env.pop('DUR_STORAGE_ROOT',None);env.pop('DUR_NET_ADDR',None)
    with tempfile.TemporaryDirectory(prefix='dur-pinned-read-') as td:
        root=Path(td);store=root/'store';store.mkdir();binary=root/('reader.exe' if os.name=='nt' else 'reader');outside=root/'outside';outside.write_bytes(b'only synthetic test data outside fixture store')
        subprocess.run([compiler,'check',src/'pinned_read_demo.dur'],check=True,env=env,timeout=60)
        subprocess.run([compiler,'build',src/'pinned_read_demo.dur',binary],check=True,env=env,timeout=240)
        tenv=dict(env,DUR_STORAGE_ROOT=str(store));counts={};native_success=0;host_special={};fixtures={}
        def run(argv,which):
            c=subprocess.run([binary,*argv],capture_output=True,env=which,timeout=10);assert c.returncode==0 and not c.stderr,(argv,c);return c.stdout
        def test(argv,expected,which=tenv,category=None):
            nonlocal native_success
            actual=run(argv,which);assert actual==expected,(argv,expected[:160],actual[:160]);k=category or actual.splitlines()[0].split(b' ',1)[0].decode();counts[k]=counts.get(k,0)+1
            if actual.startswith(b'DATA '):native_success+=1
            return actual
        def read(key,size,pin,data=None,host_error=None):
            actual=test(['read',key,str(size),pin.hex()],expected_read(key,size,pin,data,host_error),category='READ_OK' if expected_read(key,size,pin,data,host_error).startswith(b'DATA ') else expected_read(key,size,pin,data,host_error).splitlines()[0].decode())
            if data is not None and (store/key).is_file() and not (store/key).is_symlink():assert (store/key).read_bytes()==data
            return actual
        seed=bytes.fromhex(H(b''));assert valid('ledger-04.2_a') and not valid('aux.log') and not valid('a/b')
        test(['read','missing','0',seed.hex()],err(2),env,'AUTHORITY_DISABLED')
        test(['read','missing','0',seed.hex()],err(2),dict(env,DUR_STORAGE_ROOT='relative-root'),'AUTHORITY_RELATIVE')
        test(['read','missing','0',seed.hex()],err(2),dict(env,DUR_STORAGE_ROOT=str(root/'missing-dir')),'AUTHORITY_ABSENT_ROOT')
        test(['key','a'],b'VALID\n0\n',env,'PURE_NO_AUTHORITY')
        for argv in ([],['read'],['read','x'],['read','x','x','00'],['read','x','0','zz'],['read','x',str(1<<63),'00'],['unknown','x'],['host','x','extra']):test(argv,err(215),category='ERR 215')
        rng=random.Random(73)
        keys=['','a','0','z','a'*64,'a'*65,'a.b','a.b.c','a_b-9','0-0','ledger-04.2_a','.a','a.','-a','a-','_a','a_','a..b','a//b','a/b','../outside','/outside','a\\b','a:b','a%20b','CON','ABC','a B','a\t','a\n','é','a🙂','nul.txt','aux','prn.tmp','con','com0','com9.txt','com10','lpt0','lpt9.foo','lpt10']
        alphabet='abcdefghijklmnopqrstuvwxyz0123456789._-'
        for _ in range(220):keys.append(''.join(rng.choice(alphabet) for _ in range(rng.randrange(1,70))))
        alphabet+='ABCDEFGHIJKLMNOPQRSTUVWXYZ/\\: %é'
        for _ in range(180):keys.append(''.join(rng.choice(alphabet) for _ in range(rng.randrange(1,70))))
        for key in keys:
            ok=valid(key);test(['key',key],b'VALID\n0\n' if ok else b'INVALID\n0\n',category='KEY_VALID' if ok else 'KEY_INVALID')
            if not ok:
                read(key,0,seed)
                # Explicit actual host refusal: bypass the SDK lexicalizer.
                test(['host',key],err(1),category='HOST_INVALID_KEY')
        for size in (0,1,2,31,32,63,64,127,255,256,1023,1024,2048,4095,4096):
            data=rng.randbytes(size);key='payload-'+str(size);path=store/key;path.write_bytes(data);fixtures[key]=data;pin=bytes.fromhex(H(data))
            read(key,size,pin,data);test(['host',key],b'HOST '+H(data).encode()+b'\n0\n',category='HOST_VALID')
            wrong=bytes([pin[0]^1])+pin[1:];read(key,size,wrong,data);read(key,size,b'',data);read(key,size,pin+b'\0',data)
            if size>0:
                read(key,size-1,pin,data);changed=data[:-1]+bytes([data[-1]^1]);path.write_bytes(changed);read(key,size,pin,changed);path.write_bytes(data)
            if size<4096:read(key,size+1,pin,data)
            read(key,-1,pin,data);read(key,4097,pin,data)
        for _ in range(80):
            size=rng.randrange(4097);data=rng.randbytes(size);key='generated';path=store/key;path.write_bytes(data);pin=bytes.fromhex(H(data));read(key,size,pin,data)
            if size:changed=bytes([data[0]^128])+data[1:];path.write_bytes(changed);read(key,size,pin,changed)
            path.unlink()
        read('missing',0,seed);test(['host','missing'],err(3),category='HOST_MISSING')
        directory=store/'directory';directory.mkdir();host_special['directory']=True
        # All special-file targets are self-created synthetic fixtures, never user files.
        try:(store/'symlink').symlink_to(outside);host_special['symlink']=True
        except (OSError,NotImplementedError):host_special['symlink']=False
        try:os.link(outside,store/'hardlink');host_special['hardlink']=True
        except (OSError,NotImplementedError):host_special['hardlink']=False
        if hasattr(os,'mkfifo'):
            try:os.mkfifo(store/'fifo');host_special['fifo']=True
            except OSError:host_special['fifo']=False
        else:host_special['fifo']=False
        for key,available in host_special.items():
            if available:
                test(['host',key],err(2),category='HOST_SPECIAL_REFUSAL');read(key,0,seed,host_error=2)
        big=store/'large';big.write_bytes(bytes((1<<20)+1));test(['host','large'],err(5),category='HOST_LIMIT');read('large',0,seed,host_error=5)
        bigger=store/'oversdk';bigger.write_bytes(bytes(4097));read('oversdk',4096,bytes.fromhex(H(bytes(4096))),bigger.read_bytes());read('oversdk',4097,bytes.fromhex(H(bigger.read_bytes())),bigger.read_bytes())
        assert outside.read_bytes()==b'only synthetic test data outside fixture store'
        for key,data in fixtures.items():assert (store/key).read_bytes()==data
        if os.name=='posix':assert host_special['symlink'] and host_special['hardlink'] and host_special['fifo']
        print(json.dumps({'profile':'native-dur-next-pinned-storage-read','compiler_sha256':H(compiler.read_bytes()),'native_sha256':H(binary.read_bytes()),'source_sha256':{n:H((src/n).read_bytes()) for n in ('pinned_read.dur','pinned_read_demo.dur')},'cases':sum(counts.values()),'counts':counts,'actual_verified_reads':native_success,'special_file_controls':host_special,'passed':True},indent=2,sort_keys=True))
if __name__=='__main__':main()
