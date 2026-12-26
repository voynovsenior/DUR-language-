"""Finite two-hop own tail forwarding, exact wrapper accounting."""
import hashlib,os,struct,subprocess,tempfile,sys,json
from pathlib import Path
H=lambda x:hashlib.sha256(x.read_bytes()).hexdigest()
emit,meter=map(lambda x:Path(x).resolve(),sys.argv[1:3])
with tempfile.TemporaryDirectory() as td:
 d=Path(td);env={**os.environ,'DUR_STORAGE_ROOT':td};src=d/'source.dur';pr=d/'program.cig2';arg=d/'args.cja2';fuel=d/'fuel.cjf2'
 def call(exe):
  saved={f:f.read_bytes() for f in (src,pr,arg,fuel)if f.exists()}
  r=subprocess.run([exe],env=env,capture_output=True,timeout=10);assert r.returncode==0 and not r.stderr and r.stdout.endswith(b'\n0\n'),r
  assert all(f.read_bytes()==v for f,v in saved.items());return r.stdout[:-3].decode()
 helpers='pure int sub(int a,int b){return a-b;}pure int flip(int a,int b){return sub(b,a);}pure int pass(int a,int b){return flip(a,b);}'
 main='pure int main(int a,int b){return pass(a,b);}'
 src.write_text(helpers+main);first=call(emit);assert first.startswith('CIG2 ');raw=bytes.fromhex(first[5:]);assert raw.startswith(b'CIG2')
 src.write_text(main+helpers);assert call(emit)==first;pr.write_bytes(raw)
 n=0
 for a in range(-50,51):
  arg.write_bytes(b'CJA2'+bytes([2,1])+struct.pack('<q',a)+bytes([1])+struct.pack('<q',17));fuel.write_bytes(b'CJF2'+struct.pack('<H',320));r=call(meter)
  assert r.startswith(f'RESULT I64 {17-a} FUEL '),r;n+=1
  for budget,expected in [(0,'STAGE 0 FUEL wrapper FUEL 0'),(1,'STAGE 0 FUEL wrapper 1 FUEL 1')]:
   fuel.write_bytes(b'CJF2'+struct.pack('<H',budget));assert call(meter)==expected
 for bad in ['pure int main(int a){return absent(a);}',helpers+'pure int main(int a){return pass(a);}']:
  src.write_text(bad);assert call(emit).startswith('ERR ')
 print(json.dumps({'emit_sha256':H(emit),'meter_sha256':H(meter),'numeric':n,'fuel_exhausted':2*n,'canonical_reorder':1,'ordinary_refusals':2,'unexpected':0,'proof':False},indent=2))
