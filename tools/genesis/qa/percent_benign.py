"""Own canonical raw byte component fixtures; no URL or external target."""
import argparse,hashlib,json,os,subprocess,tempfile
from pathlib import Path
from urllib.parse import quote_from_bytes
H=lambda b:hashlib.sha256(b).hexdigest()
p=argparse.ArgumentParser();p.add_argument('compiler',type=Path);p.add_argument('source',type=Path);p.add_argument('report',type=Path);a=p.parse_args()
compiler=a.compiler.resolve();source=a.source.resolve();env=os.environ.copy();env.pop('DUR_STORAGE_ROOT',None)
with tempfile.TemporaryDirectory()as td:
 root=Path(td);store=root/'store';store.mkdir();case=store/'percent.dpc';binary=root/'app'
 subprocess.run([compiler,'build',source/'percent_demo.dur',binary],env=env,check=True,capture_output=True,timeout=240)
 tenv={**env,'DUR_STORAGE_ROOT':str(store)}
 def check(raw,want):
  case.write_bytes(raw);r=subprocess.run([binary],capture_output=True,env=tenv,timeout=10);assert not r.returncode and not r.stderr and r.stdout==want,(raw,r.stdout,want);assert case.read_bytes()==raw
 value=lambda b:b'VALUE '+b.hex().encode()+b'\n0\n'
 vals=[b'',b'abc-._~',b'hello world',b'+',b'%',bytes(range(256)),bytes(256),b'a'*256,'Привет'.encode()]+[bytes([x])for x in range(256)]
 for raw in vals:
  enc=quote_from_bytes(raw,safe='').encode();check(b'DPC1\x01'+raw,value(enc));check(b'DPC1\x02'+enc,value(raw))
 for bad in (b'raw space',b'raw+',b'%41',b'%ab',b'%'):
  check(b'DPC1\x02'+bad,b'ERR 194\n0\n')
 check(b'DPC1\x01'+b'a'*257,b'ERR 193\n0\n')
 a.report.write_text(json.dumps({'compiler':H(compiler.read_bytes()),'native':H(binary.read_bytes()),'byte_encode_decode':2*len(vals),'ordinary_invalid_or_size':6,'unexpected':0,'proof':False},indent=2)+'\n')
