"""Finite numeric version ordering check on native generated code, ordinary invalid syntax."""
import argparse,hashlib,itertools,json,os,subprocess,tempfile
from pathlib import Path
H=lambda b:hashlib.sha256(b).hexdigest()
M=2**32-1
p=argparse.ArgumentParser();p.add_argument('compiler',type=Path);p.add_argument('source',type=Path);p.add_argument('report',type=Path);a=p.parse_args()
compiler=a.compiler.resolve();source=a.source.resolve();env=os.environ.copy();env.pop('DUR_STORAGE_ROOT',None)
with tempfile.TemporaryDirectory()as td:
 root=Path(td);store=root/'store';store.mkdir();case=store/'version.txt';binary=root/'app'
 subprocess.run([compiler,'build',source/'numeric_version_demo.dur',binary],env=env,check=True,capture_output=True,timeout=240)
 tenv={**env,'DUR_STORAGE_ROOT':str(store)}
 def check(raw,want):
  case.write_bytes(raw);r=subprocess.run([binary],capture_output=True,env=tenv,timeout=10);assert r.returncode==0 and not r.stderr and r.stdout==want,(raw,r.stdout,want);assert case.read_bytes()==raw
 vals=[(0,0,0),(0,0,M),(0,1,0),(1,9,99),(1,10,0),(10,0,0),(M,0,0),(M,M,M)]
 n=0
 for x,y in itertools.product(vals,repeat=2):
  raw=('.'.join(map(str,x))+'|'+'.'.join(map(str,y))).encode();check(raw,f'ORDER {(x>y)-(x<y)}\n0\n'.encode());n+=1
 for x,want in [(b'1.2.3-beta',190),(b'0.01.2',190),(b'0.0.4294967296',191),(b'0.0.0',None)]:
  if want is None:continue
  check(x+b'|1.2.3',f'ERR {want}\n0\n'.encode());check(b'1.2.3|'+x,f'ERR {want}\n0\n'.encode())
 a.report.write_text(json.dumps({'compiler':H(compiler.read_bytes()),'native':H(binary.read_bytes()),'ordered_pairs':n,'ordinary_invalid_syntax_or_overflow':6,'unexpected':0,'proof':False},indent=2)+'\n')
