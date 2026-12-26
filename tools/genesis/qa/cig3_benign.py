"""Own conditional tail-forward wrapper: selected branch, exact fuel/PC."""
import hashlib,os,struct,subprocess,tempfile,sys,json
from pathlib import Path
H=lambda x:hashlib.sha256(x.read_bytes()).hexdigest()
emit,meter=map(lambda x:Path(x).resolve(),sys.argv[1:3])
with tempfile.TemporaryDirectory() as td:
 d=Path(td);env={**os.environ,'DUR_STORAGE_ROOT':td};src=d/'source.dur';pr=d/'program.cig3';arg=d/'args.cja3';fuel=d/'fuel.cjf3'
 def call(exe):
  saved={f:f.read_bytes() for f in (src,pr,arg,fuel)if f.exists()}
  r=subprocess.run([exe],env=env,capture_output=True,timeout=10);assert r.returncode==0 and not r.stderr and r.stdout.endswith(b'\n0\n'),r
  assert all(f.read_bytes()==v for f,v in saved.items());return r.stdout[:-3].decode()
 helpers='pure int twice(int a){return a*2;}pure int zero(int a){return a-a;}pure int pick(bool b,int a){if(b){return twice(a);}else{return zero(a);}}'
 main='pure int main(bool b,int a){return pick(b,a);}'
 src.write_text(helpers+main);first=call(emit);assert first.startswith('CIG3 ');raw=bytes.fromhex(first[5:]);assert raw.startswith(b'CIG3')
 src.write_text(main+helpers);assert call(emit)==first;pr.write_bytes(raw)
 n=0;traps=0; budgets=0
 for a in list(range(-50,51))+[-(1<<63),(1<<63)-1]:
  for b in (False,True):
   arg.write_bytes(b'CJA3'+bytes([2,2,int(b),1])+struct.pack('<q',a));fuel.write_bytes(b'CJF3'+struct.pack('<H',320));r=call(meter)
   want=2*a if b else 0
   if -(1<<63)<=want<(1<<63):assert r=='RESULT I64 '+str(want)+' FUEL 6',r;n+=1
   else:assert r=='STAGE 0 TRAP overflow 3 FUEL 5',r;traps+=1
   for budget,expected in [(0,'STAGE 0 FUEL branch wrapper FUEL 0'),(1,'STAGE 0 FUEL exhausted 0 FUEL 1')]:
    fuel.write_bytes(b'CJF3'+struct.pack('<H',budget));assert call(meter)==expected;budgets+=1
 for bad in ['pure int main(int a){return absent(a);}',helpers+'pure int main(int a){return pick(a,a);}']:
  src.write_text(bad);assert call(emit).startswith('ERR ')
 print(json.dumps({'emit_sha256':H(emit),'meter_sha256':H(meter),'numeric':n,'chosen_overflow':traps,'fuel_exact':budgets,'canonical_reorder':1,'ordinary_refusals':2,'unexpected':0,'proof':False},indent=2))
