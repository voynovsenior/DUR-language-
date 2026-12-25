#!/usr/bin/env python3
"""Independent Python Gregorian datetime/timedelta oracle; no host timezone dependence."""
import argparse, datetime as dt, hashlib, json, os, random, re, struct, subprocess, tempfile
from pathlib import Path
MIN=-(1<<63);MAX=(1<<63)-1;FIRST=-62135596800;LAST=253402300799;EPOCH=dt.datetime(1970,1,1)

def H(b):return hashlib.sha256(b).hexdigest()
def err(n):return f'ERR {n}\n0\n'.encode()
def ints(*values):return b''.join(struct.pack('<q',x) for x in values)
def frame(m,p):return b'DTC1'+bytes([m])+p
def seconds(d):
    delta=d-EPOCH;return delta.days*86400+delta.seconds

def canonical(d):return f'{d.year:04d}-{d.month:02d}-{d.day:02d}T{d.hour:02d}:{d.minute:02d}:{d.second:02d}Z'.encode('ascii')
def oracle(data):
    if not 5<=len(data)<=53 or data[:4]!=b'DTC1':return err(173)
    m=data[4];p=data[5:]
    if m==1:
        match=re.fullmatch(rb'([0-9]{4})-([0-9]{2})-([0-9]{2})T([0-9]{2}):([0-9]{2}):([0-9]{2})Z',p)
        if match is None:return err(172)
        try:return f'TIME {seconds(dt.datetime(*map(int,match.groups())))}\n0\n'.encode()
        except (ValueError,OverflowError):return err(170)
    if m==2:
        if len(p)!=8:return err(173)
        x=struct.unpack('<q',p)[0]
        if not FIRST<=x<=LAST:return err(171)
        return b'UTC '+canonical(EPOCH+dt.timedelta(seconds=x))+b'\n0\n'
    if m in (3,4):
        if len(p)!=16:return err(173)
        a,b=struct.unpack('<qq',p)
        if not FIRST<=a<=LAST:return err(171)
        if m==3:
            if not FIRST<=a+b<=LAST:return err(171)
            return f'TIME {a+b}\n0\n'.encode()
        if not FIRST<=b<=LAST:return err(171)
        return f'DIFF {a-b}\n0\n'.encode()
    if m==5:
        if len(p)!=48:return err(173)
        try:return f'TIME {seconds(dt.datetime(*struct.unpack("<6q",p)))}\n0\n'.encode()
        except (ValueError,OverflowError):return err(170)
    return err(173)
def main():
    assert __debug__ and seconds(dt.datetime(1,1,1))==FIRST and seconds(dt.datetime(9999,12,31,23,59,59))==LAST
    p=argparse.ArgumentParser();p.add_argument('compiler',type=Path);p.add_argument('--source-dir',type=Path,default=Path(__file__).resolve().parents[3]/'examples/genesis/time');args=p.parse_args();compiler=args.compiler.resolve(strict=True);src=args.source_dir.resolve(strict=True)
    env=os.environ.copy();env.pop('DUR_STORAGE_ROOT',None);env.pop('DUR_NET_ADDR',None)
    with tempfile.TemporaryDirectory(prefix='dur-utc-calendar-') as td:
        root=Path(td);store=root/'store';store.mkdir();case=store/'calendar.dtc';suffix='.exe' if os.name=='nt' else '';binary=root/('calendar'+suffix)
        subprocess.run([compiler,'check',src/'utc_calendar_demo.dur'],check=True,env=env,timeout=60)
        subprocess.run([compiler,'build',src/'utc_calendar_demo.dur',binary],check=True,env=env,timeout=240)
        def run(e):
            c=subprocess.run([binary],capture_output=True,env=e,timeout=10);assert c.returncode==0 and not c.stderr,c;return c.stdout
        assert run(env)==b'-1\n';tenv=dict(env,DUR_STORAGE_ROOT=str(store));assert run(tenv)==b'-2\n';counts={};roundtrips=0
        def test(data):
            expected=oracle(data);case.write_bytes(data);actual=run(tenv);assert actual==expected,(data.hex(),expected,actual);assert case.read_bytes()==data;k=actual.splitlines()[0].decode() if actual.startswith(b'ERR') else actual.split(b' ',1)[0].decode();counts[k]=counts.get(k,0)+1;return actual
        def roundtrip(ts):
            nonlocal roundtrips
            raw=test(frame(2,ints(ts))).splitlines()[0][4:];from_date=test(frame(1,raw));assert int(from_date.splitlines()[0][5:])==ts;d=EPOCH+dt.timedelta(seconds=ts);fields=(d.year,d.month,d.day,d.hour,d.minute,d.second);assert int(test(frame(5,ints(*fields))).splitlines()[0][5:])==ts;roundtrips+=1
        rng=random.Random(69)
        for ts in [FIRST,FIRST+1,FIRST+86399,FIRST+86400,-86401,-86400,-86399,-2,-1,0,1,2,86399,86400,86401,LAST-86400,LAST-1,LAST]+[rng.randrange(FIRST,LAST+1) for _ in range(500)]:roundtrip(ts)
        for y in [1,4,100,400,1582,1600,1700,1800,1899,1900,1969,1970,1999,2000,2004,2024,2100,2400,9999]:
            for m in range(1,13):
                first=dt.datetime(y,m,1);roundtrip(seconds(first));
                if first>dt.datetime(1,1,1):roundtrip(seconds(first)-1)
            test(frame(5,ints(y,2,29,0,0,0)))
        for ts in [MIN,FIRST-1,FIRST,-1,0,1,LAST,LAST+1,MAX]:
            test(frame(2,ints(ts)))
            for delta in [MIN,MAX,-86400,-1,0,1,86400,FIRST,LAST]:test(frame(3,ints(ts,delta)))
            for other in [MIN,FIRST,-1,0,LAST,MAX]:test(frame(4,ints(ts,other)))
        for _ in range(300):
            a=rng.randrange(FIRST,LAST+1);b=rng.randrange(FIRST,LAST+1);test(frame(3,ints(a,b-a)));test(frame(4,ints(a,b)))
        for raw in [b'',b'1970-01-01',b'1970-01-01T00:00:00+00:00',b'1970-01-01t00:00:00z',b'1970-01-01T00:00:00Z\n',b'1970-01-01T00:00:00.0Z',b'1970-1-01T00:00:00Z',b'19x0-01-01T00:00:00Z',b'\xff970-01-01T00:00:00Z',b'0000-01-01T00:00:00Z',b'1900-02-29T00:00:00Z',b'2024-02-30T00:00:00Z',b'2024-13-01T00:00:00Z',b'2024-01-00T00:00:00Z',b'2024-01-01T24:00:00Z',b'2024-01-01T00:60:00Z',b'2024-01-01T00:00:60Z']:test(frame(1,raw))
        valid=[2024,2,29,23,59,59]
        for i in range(6):
            for value in [MIN,MAX,-1,0,10000]:
                v=valid.copy();v[i]=value;test(frame(5,ints(*v)))
        for bad in [b'',b'DTC1',bytes(54),b'NOPE\x02',frame(6,b''),frame(2,b'\0'),frame(3,ints(0)),frame(4,ints(0,0,0)),frame(5,ints(1,2))]:test(bad)
        print(json.dumps({'profile':'native-dur-next-proleptic-gregorian-utc','compiler_sha256':H(compiler.read_bytes()),'native_sha256':H(binary.read_bytes()),'source_sha256':{n:H((src/n).read_bytes()) for n in ('utc_calendar.dur','utc_calendar_demo.dur')},'cases':sum(counts.values()),'counts':counts,'actual_roundtrips':roundtrips,'authority_checks':2,'passed':True},indent=2,sort_keys=True))
if __name__=='__main__':main()
