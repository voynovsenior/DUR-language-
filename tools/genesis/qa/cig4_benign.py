"""Own conditional+tail wrapper with selected path, exact fuel and prior CIG3 body."""
import hashlib,os,struct,subprocess,tempfile,sys,json
from pathlib import Path
H=lambda x:hashlib.sha256(x.read_bytes()).hexdigest()
emit,meter,old=map(lambda x:Path(x).resolve(),sys.argv[1:4])
with tempfile.TemporaryDirectory() as td:
 d=Path(td);env={**os.environ,'DUR_STORAGE_ROOT':td};src=d/'source.dur';pr=d/'program.cig4';arg=d/'args.cja4';fuel=d/'fuel.cjf4'
 def call(exe):
  saved={f:f.read_bytes() for f in (src,pr,arg,fuel)if f.exists()}
  r=subprocess.run([exe],env=env,capture_output=True,timeout=10);assert r.returncode==0 and not r.stderr and r.stdout.endswith(b'\n0\n'),r
  assert all(f.read_bytes()==v for f,v in saved.items());return r.stdout[:-3].decode()
 helpers='pure int f(int a){return a*2;}pure int g(int a){return f(a);}pure int p(bool b,int a,int c){if(b){return g(a);}else{return f(c);}}'
 main='pure int main(bool b,int a,int c){return p(b,a,c);}'
 src.write_text(helpers+main);first=call(emit);assert first.startswith('CIG4 ');raw=bytes.fromhex(first[5:]);assert raw.startswith(b'CIG4');assert call(old).startswith('ERR ')
 src.write_text(main+helpers);assert call(emit)==first;pr.write_bytes(raw)
 n=0;traps=0;budgets=0
 for a in list(range(-50,51))+[-(1<<63),(1<<63)-1]:
  for yes in (False,True):
   b=17;arg.write_bytes(b'CJA4'+bytes([3,2,int(yes),1])+struct.pack('<q',a)+bytes([1])+struct.pack('<q',b));fuel.write_bytes(b'CJF4'+struct.pack('<H',320));r=call(meter)
   want=2*a if yes else 2*b
   if -(1<<63)<=want<(1<<63):assert r=='RESULT I64 '+str(want)+' FUEL '+str(7 if yes else 6),r;n+=1
   else:assert r=='STAGE 0 TRAP overflow 3 FUEL '+str(6 if yes else 5),r;traps+=1
   expected=[(0,'STAGE 0 FUEL branch wrapper FUEL 0'),(1,'STAGE 0 FUEL wrapper 1 FUEL 1'if yes else'STAGE 0 FUEL exhausted 0 FUEL 1'),(2,'STAGE 0 FUEL exhausted 0 FUEL 2'if yes else'STAGE 0 FUEL exhausted 1 FUEL 2')]
   for budget,val in expected:
    fuel.write_bytes(b'CJF4'+struct.pack('<H',budget));assert call(meter)==val;budgets+=1
 prior='pure int one(int a){return a+1;}pure int zero(int a){return a-a;}pure int pick(bool yes,int a){if(yes){return one(a);}else{return zero(a);}}pure int main(bool yes,int a){return pick(yes,a);}'
 src.write_text(prior);new=call(emit);before=call(old);assert new.startswith('CIG4 ')and before.startswith('CIG3 ')and bytes.fromhex(new[5:])[4:]==bytes.fromhex(before[5:])[4:]
 for bad in ['pure int main(int a){return absent(a);}',helpers+'pure int main(int a){return p(a,a,a);}']:
  src.write_text(bad);assert call(emit).startswith('ERR ')
 print(json.dumps({'emit_sha256':H(emit),'meter_sha256':H(meter),'prior_emit_sha256':H(old),'numeric':n,'chosen_overflow':traps,'fuel_exact':budgets,'canonical_reorder':1,'prior_cig3_body_exact':1,'prior_new_scope_refusal':1,'ordinary_refusals':2,'unexpected':0,'proof':False},indent=2))
