#!/usr/bin/env python3
"""Independent Python bytes/regex reference for the deliberately narrow HTTP frame profile."""
import argparse, hashlib, json, os, random, re, subprocess, tempfile
from pathlib import Path
METHODS = {v: i for i,v in enumerate((b'GET',b'POST',b'PUT',b'PATCH',b'DELETE',b'OPTIONS'),1)}
TOKEN = re.compile(rb"[!#$%&'*+\-.^_`|~0-9A-Za-z]+")
HOST = re.compile(rb'[A-Za-z0-9.\-:\[\]]+')
LENGTH = re.compile(rb'(?:0|[1-9][0-9]{0,3})')
VISIBLE = re.compile(rb'[ -~]*')
class Refuse(Exception): pass
def fail(code): raise Refuse(code)
def digest(data): return hashlib.sha256(data).hexdigest()
def line(data, at):
    # The first non-printable byte must be the CR of a CRLF. A line has at most 512 visible bytes.
    m=VISIBLE.match(data,at); stop=m.end()
    if stop-at>512: fail(200)
    if data[stop:stop+2]!=b'\r\n': fail(201)
    return data[at:stop],stop+2

def oracle(data):
    try:
        if not 4<=len(data)<=4096:fail(200)
        start, at=line(data,0); target_offset=target_length=0
        if start.startswith(b'HTTP/1.1 '):
            kind=2
            m=re.fullmatch(rb'HTTP/1\.1 ([0-9]{3}) (.*)',start)
            if not m:fail(201)
            code=int(m.group(1))
            if not 200<=code<=599 or code in (204,205,304):fail(203)
        else:
            kind=1
            method,sep,rest=start.partition(b' ')
            if not method or not sep:fail(201)
            if method not in METHODS:fail(203)
            code=METHODS[method];target,sep,version=rest.partition(b' ')
            if not target or not sep or version!=b'HTTP/1.1':fail(201)
            if not target.startswith(b'/') or b'#' in target or b'\\' in target:fail(203)
            target_offset=len(method)+1;target_length=len(target)
        count=0;host=False;length=None
        while True:
            row,at=line(data,at)
            if not row:break
            if count==32:fail(200)
            name,sep,value=row.partition(b':')
            if not sep or not TOKEN.fullmatch(name):fail(201)
            name=name.lower();value=value.strip(b' ')
            if name in (b'transfer-encoding',b'trailer',b'upgrade'):fail(203)
            if name==b'content-length':
                if length is not None or not LENGTH.fullmatch(value) or int(value)>1024:fail(202)
                length=int(value)
            if name==b'host':
                if kind!=1 or host or not HOST.fullmatch(value):fail(204)
                host=True
            count+=1
        if kind==1 and not host:fail(204)
        if kind==2 and length is None:fail(202)
        if length is None:length=0
        if len(data)-at!=length:fail(202)
        return ('HTTP '+' '.join(str(x) for x in (kind,code,target_offset,target_length,at,length,count))+'\n0\n').encode()
    except Refuse as e:return f'ERR {e.args[0]}\n0\n'.encode()

def req(method=b'GET',target=b'/',headers=(b'Host: example.test',),body=b''):
    return b' '.join((method,target,b'HTTP/1.1'))+b'\r\n'+b''.join(h+b'\r\n' for h in headers)+b'\r\n'+body

def res(status=200,reason=b'OK',headers=(b'Content-Length: 0',),body=b''):
    return b'HTTP/1.1 '+str(status).encode()+b' '+reason+b'\r\n'+b''.join(h+b'\r\n' for h in headers)+b'\r\n'+body

def cases():
    # Fixed positive/negative controls first, with independently known status.
    fixed=[(req(),b'HTTP 1 1 4 1 38 0 1\n0\n'),(res(),b'HTTP 2 200 0 0 38 0 1\n0\n')]
    for data,expected in fixed:
        # Exact byte offset check not tied to parser implementation.
        expected=expected.replace(b' 38 ',b' '+str(len(data)).encode()+b' ')
        assert oracle(data)==expected,(data,expected,oracle(data))
        yield data
    negatives=[(req(headers=()),204),(req(headers=(b'Host: x',b'hOsT: y')),204),(req(headers=(b'Host: x y',)),204),(req(headers=(b'Host : x',)),201),(req(headers=(b'Host: x',b'Transfer-Encoding: chunked')),203),(res(headers=(b'Transfer-Encoding: chunked',b'Content-Length: 0')),203),(res(headers=()),202),(res(101),203),(res(204),203),(res(205),203),(res(304),203),(req(method=b'HEAD'),203),(req(target=b'http://x/'),203),(req(target=b'/path#fragment'),203),(req(target=b'/a\\b'),203),(req(headers=(b'Host: x',b'Content-Length: 0',b'CONTENT-LENGTH: 0')),202),(req(headers=(b'Host: x',b'Content-Length: 1, 1'),body=b'a'),202),(req(headers=(b'Host: x',b'Content-Length: 01'),body=b'a'),202),(req(headers=(b'Host: x',b'Content-Length: +1'),body=b'a'),202),(req(headers=(b'Host: x',b'Content-Length: -1')),202),(req(headers=(b'Host: x',b'Content-Length: 1025')),202),(req(headers=(b'Host: x',b'Content-Length: 1')),202),(req(body=b'extra'),202),(req(headers=(b'Host: x',b'Content-length: 0\t')),201),(req(headers=(b'Host: x',b' x:y')),201),(req(headers=(b'Host: x',b'X:\x80')),201),(req(headers=(b'Host: x',b'x:y\nz')),201),(req(headers=(b'Host: x',b'Upgrade: websocket')),203),(req(headers=(b'Host: x',b'Trailer: X')),203),(res(headers=(b'Content-Length: 0',b'Host: x')),204),(req(headers=(b'Host: x',)+(b'X: x',)*32),200),(req(headers=(b'Host: x',b'X:'+b'a'*511)),200),(req()[:-1],201),(b'\r\n\r\n',201),(b'GET / HTTP/1.0\r\nHost: x\r\n\r\n',201),(req()+req(),202),(bytes(4097),200)]
    for data,code in negatives:
        assert oracle(data)==f'ERR {code}\n0\n'.encode(),(code,data,oracle(data));yield data
    rng=random.Random(72)
    for method in METHODS:
        for size in (0,1,2,63,64,127,255,512,1023,1024):
            body=rng.randbytes(size);headers=(b'hOsT: [2001:db8::1]:8080',b'content-LENGTH: '+str(size).encode(),b'X-Trace: value',b'X-Trace: second')
            data=req(method,b'/path?a=1&b=%20',headers,body);assert oracle(data).startswith(b'HTTP');yield data
    for status in (200,201,206,301,302,400,404,429,500,503,599):
        for size in (0,1,2,63,255,512,1024):
            body=rng.randbytes(size);data=res(status,b'',(b'CoNtEnT-lEnGtH:  '+str(size).encode()+b'  ',b'X-Empty:'),body);assert oracle(data).startswith(b'HTTP');yield data
    for count in (1,2,31,32):
        for width in (0,1,31,100,510):
            yield req(headers=(b'Host: x',)+(b'X:'+b'x'*width,)*(count-1))
    # Deterministic generated accepted frames, plus single-byte mutations and truncations;
    # no blanket claim all header mutations necessarily invalidate the frame.
    for _ in range(250):
        n=rng.randrange(1025);body=rng.randbytes(n)
        if rng.randrange(2): data=req(rng.choice(tuple(METHODS)),b'/'+rng.randbytes(12).hex().encode(),(b'HOST: example.test',b'Content-Length: '+str(n).encode(),b'X-Value: '+rng.randbytes(20).hex().encode()),body)
        else:data=res(rng.choice((200,206,400,503)),b'OK',(b'content-length: '+str(n).encode(),),body)
        assert oracle(data).startswith(b'HTTP');yield data
        # First CRLF-delimited header region only, to challenge framing and syntax.
        end=data.index(b'\r\n\r\n')+4;i=rng.randrange(end);yield data[:i]+bytes([rng.randrange(256)])+data[i+1:]
        yield data[:rng.randrange(len(data))]
        yield data+b'X'
    for _ in range(300):yield rng.randbytes(rng.randrange(513))
    for b in range(256):yield req(headers=(b'Host: x',b'X:'+bytes([b])))

def main():
    assert __debug__
    p=argparse.ArgumentParser();p.add_argument('compiler',type=Path);p.add_argument('--source-dir',type=Path,default=Path(__file__).resolve().parents[3]/'examples/genesis/http');args=p.parse_args();compiler=args.compiler.resolve(strict=True);src=args.source_dir.resolve(strict=True)
    env=os.environ.copy();env.pop('DUR_STORAGE_ROOT',None);env.pop('DUR_NET_ADDR',None)
    with tempfile.TemporaryDirectory(prefix='dur-http-frame-') as td:
        root=Path(td);store=root/'store';store.mkdir();case=store/'frame.http';binary=root/('frame.exe' if os.name=='nt' else 'frame')
        subprocess.run([compiler,'check',src/'http_frame_demo.dur'],check=True,env=env,timeout=60)
        subprocess.run([compiler,'build',src/'http_frame_demo.dur',binary],check=True,env=env,timeout=240)
        def run(e):
            c=subprocess.run([binary],capture_output=True,env=e,timeout=15);assert c.returncode==0 and not c.stderr,c;return c.stdout
        assert run(env)==b'-1\n';tenv=dict(env,DUR_STORAGE_ROOT=str(store));assert run(tenv)==b'-2\n';counts={};bodies=0
        for data in cases():
            expected=oracle(data);case.write_bytes(data);actual=run(tenv);assert actual==expected,(data[:560].hex(),expected,actual);assert case.read_bytes()==data
            fields=actual.splitlines()[0].split()
            if fields[0]==b'HTTP':
                k='REQUEST' if fields[1]==b'1' else 'RESPONSE';off,size=map(int,fields[5:7]);assert len(data[off:])==size;bodies+=int(size>0)
            else:k=' '.join(x.decode() for x in fields)
            counts[k]=counts.get(k,0)+1
        print(json.dumps({'profile':'native-dur-next-http-frame','compiler_sha256':digest(compiler.read_bytes()),'native_sha256':digest(binary.read_bytes()),'source_sha256':{n:digest((src/n).read_bytes()) for n in ('http_frame.dur','http_frame_demo.dur')},'cases':sum(counts.values()),'counts':counts,'actual_nonempty_bodies':bodies,'authority_checks':2,'passed':True},indent=2,sort_keys=True))
if __name__=='__main__':main()
