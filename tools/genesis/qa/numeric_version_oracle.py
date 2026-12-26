#!/usr/bin/env python3
"""Independent numeric version comparisons on native DUR examples."""
import argparse, hashlib, json, os, random, re, subprocess, tempfile
from pathlib import Path
H=lambda b:hashlib.sha256(b).hexdigest()
M=2**32-1
def text(v):return '.'.join(map(str,v)).encode()
def oracle(data):
    if not 11<=len(data)<=65 or data.count(b'|')!=1:return b'ERR 192\n0\n'
    versions=[]
    for s in data.split(b'|'):
        if not 5<=len(s)<=32 or re.fullmatch(rb'(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)',s) is None:return b'ERR 190\n0\n'
        v=tuple(map(int,s.split(b'.')))
        if max(v)>M:return b'ERR 191\n0\n'
        versions.append(v)
    a,b=versions;return f'ORDER {(a>b)-(a<b)}\n0\n'.encode()
if __name__=='__main__':
    assert __debug__
    p=argparse.ArgumentParser();p.add_argument('compiler',type=Path);p.add_argument('--source-dir',type=Path,default=Path(__file__).resolve().parents[3]/'examples/genesis/version');a=p.parse_args()
    compiler=a.compiler.resolve(strict=True);src=a.source_dir.resolve(strict=True)
    env=os.environ.copy();env.pop('DUR_STORAGE_ROOT',None);env.pop('DUR_NET_ADDR',None)
    with tempfile.TemporaryDirectory(prefix='dur-numeric-version-') as td:
        root=Path(td);store=root/'store';store.mkdir();case=store/'version.txt';binary=root/('version.exe' if os.name=='nt' else 'version')
        subprocess.run([compiler,'check',src/'numeric_version_demo.dur'],check=True,env=env,timeout=60,capture_output=True)
        subprocess.run([compiler,'build',src/'numeric_version_demo.dur',binary],check=True,env=env,timeout=240,capture_output=True)
        def run(e):
            r=subprocess.run([binary],capture_output=True,env=e,timeout=10);assert r.returncode==0 and not r.stderr,r;return r.stdout
        assert run(env)==b'-1\n';tenv=dict(env,DUR_STORAGE_ROOT=str(store));assert run(tenv)==b'-2\n'
        counts={}
        def test(data):
            expected=oracle(data);case.write_bytes(data);actual=run(tenv);assert actual==expected,(data,expected,actual);assert case.read_bytes()==data;k=expected.splitlines()[0].decode();counts[k]=counts.get(k,0)+1
        values=[(0,0,0),(0,0,1),(1,2,10),(1,10,2),(M,M,M),(M,M,M-1),(M-1,M,M)]
        for a in values:
            for b in values:test(text(a)+b'|'+text(b))
        rng=random.Random(82)
        for _ in range(350):
            a=tuple(rng.randrange(M+1) for _ in range(3));b=tuple(rng.randrange(M+1) for _ in range(3));test(text(a)+b'|'+text(b));test(text(b)+b'|'+text(a));test(text(a)+b'|'+text(a))
        for bad in [b'01.2.3',b'0.02.3',b'0.2.03',b'1.2.',b'.2.3',b'1..3',b'-1.2.3',b'+1.2.3',b'1.2.3-alpha',b'1.2.3+build',b'1.2.3\n',b'4294967296.0.0',b'0.4294967296.0',b'0.0.4294967296',b'4294967296.0.x',b'4294967296.01.0',b'9999999999.1.1',b'1.2.3.4',b'1.2.\xff',b'1.2.\xc2\xb2']:
            test(bad+b'|'+b'100.200.300');test(b'100.200.300|'+bad)
        for bad in [b'',b'0.0.0',b'0.0.0||0.0.0',b'0.0.0|'+b'0'*70,b'0.0.0:0.0.0']:test(bad)
        print(json.dumps({'profile':'native-dur-next-canonical-numeric-version','compiler_sha256':H(compiler.read_bytes()),'native_sha256':H(binary.read_bytes()),'source_sha256':{n:H((src/n).read_bytes()) for n in ('numeric_version.dur','numeric_version_demo.dur')},'cases':sum(counts.values()),'counts':counts,'authority_checks':2,'passed':True},indent=2,sort_keys=True))
