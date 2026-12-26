"""Finite own named calls, memory-independent mathematical outputs and bounded budget."""
import hashlib,os,struct,subprocess,tempfile,sys,json
from pathlib import Path
H=lambda x:hashlib.sha256(x.read_bytes()).hexdigest()
emit,meter=map(lambda x:Path(x).resolve(),sys.argv[1:3])
with tempfile.TemporaryDirectory() as td:
 d=Path(td);env={**os.environ,'DUR_STORAGE_ROOT':td};src=d/'source.dur';pr=d/'program.cibe';arg=d/'args.ciae';fuel=d/'fuel.cife'
 def call(exe):
  saved={f:f.read_bytes() for f in (src,pr,arg,fuel)if f.exists()}
  r=subprocess.run([exe],env=env,capture_output=True,timeout=10);assert r.returncode==0 and not r.stderr and r.stdout.endswith(b'\n0\n'),r
  assert all(f.read_bytes()==v for f,v in saved.items());return r.stdout[:-3].decode()
 helpers='pure int addtwo(int a){return a+2;}pure int triple(int a){return a*3;}'
 main='pure int main(int a){int b=addtwo(a);int c=triple(b);return addtwo(c);}'
 src.write_text(helpers+main);first=call(emit);assert first.startswith('CIBE ');raw=bytes.fromhex(first[5:]);assert raw.startswith(b'CIBE')
 src.write_text(main+helpers);assert call(emit)==first;pr.write_bytes(raw)
 n=0
 for a in range(-50,51):
  arg.write_bytes(b'CIAE'+bytes([1,1])+struct.pack('<q',a));fuel.write_bytes(b'CIFE'+struct.pack('<H',320));r=call(meter)
  assert r.startswith(f'RESULT I64 {3*(a+2)+2} FUEL '),r;n+=1
  fuel.write_bytes(b'CIFE'+struct.pack('<H',0));x=call(meter);assert 'FUEL exhausted' in x,x
 for bad in ['pure int main(int a){return absent(a);}',helpers+'pure int main(int a){return triple();}']:
  src.write_text(bad);assert call(emit).startswith('ERR ')
 print(json.dumps({'emit_sha256':H(emit),'meter_sha256':H(meter),'numeric':n,'fuel_exhausted':n,'canonical_reorder':1,'ordinary_refusals':2,'unexpected':0,'proof':False},indent=2))
