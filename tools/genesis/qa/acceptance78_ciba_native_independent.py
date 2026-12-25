#!/usr/bin/env python3
"""Hand-coded CIBA wire and arithmetic/closed-form fuel oracle; no general proof."""
import argparse,collections,hashlib,itertools,json,os,struct,subprocess,tempfile
from pathlib import Path
MIN=-(1<<63);MAX=(1<<63)-1
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def wire(ops):
 out=b'CIBA'+bytes([len(ops)])
 for op,arg in ops:
  out+=bytes([op])
  if op==1:out+=struct.pack('<q',arg)
  elif op in {5,12,13,14,15,21,22,23,24,25}:out+=bytes([arg])
 return out
def cia(args):return b'CIAA'+bytes([len(args)])+b''.join(bytes([2,int(x)]) if type(x)is bool else b'\x01'+struct.pack('<q',x)for x in args)
CASES={
'count':('pure int main(int n){mut int x=0;while(x<n){x=x+1;}return x;}',[(21,0),(1,0),(23,1),(28,0),(12,1),(12,0),(8,0),(29,0),(12,1),(1,1),(2,0),(25,1),(30,0),(12,1),(15,1)]),
'decrement':('pure int main(int n){mut int x=n;while(x!=0){x=x-1;}return x;}',[(21,0),(12,0),(23,1),(28,0),(12,1),(1,0),(7,0),(29,0),(12,1),(1,1),(3,0),(25,1),(30,0),(12,1),(15,1)]),
'bool':('pure bool main(bool a){mut bool x=a;while(x){x=!x;}return x;}',[(22,0),(12,0),(24,1),(28,0),(12,1),(29,0),(12,1),(20,0),(25,1),(30,0),(12,1),(15,2)]),
'lazy':('pure int main(int a,bool b){mut int x=a;while(b){x=x/0;}return x;}',[(21,0),(22,1),(12,0),(23,2),(28,0),(12,1),(29,0),(12,2),(1,0),(26,0),(25,2),(30,0),(12,2),(15,1)]),
'boundary':('pure int main(int n){mut int x=0;while(x<n){x=x+1;}return -(-x);}',[(21,0),(1,0),(23,1),(28,0),(12,1),(12,0),(8,0),(29,0),(12,1),(1,1),(2,0),(25,1),(30,0),(12,1),(19,0),(19,0),(15,1)]),
'boundary_plus':('pure int main(int n){mut int x=0;while(x<n){x=x+1;}return -(-(-x));}',[(21,0),(1,0),(23,1),(28,0),(12,1),(12,0),(8,0),(29,0),(12,1),(1,1),(2,0),(25,1),(30,0),(12,1),(19,0),(19,0),(19,0),(15,1)])
}
def oracle(kind,av):
 x=av[0]
 if kind=='bool':return 'RESULT BOOL false'
 if kind=='lazy':return 'TRAP division_by_zero 9' if av[1] else f'RESULT I64 {x}'
 if kind=='decrement':
  if 0<=x<=50:return 'RESULT I64 0'
  if MIN<=x<MIN+51:return 'TRAP overflow 10'
  return 'TRAP fuel 12'
 n=max(0,x)
 if n>50:return 'TRAP fuel 12'
 if kind=='boundary_plus' and n==50:return 'TRAP fuel 17'
 return 'RESULT I64 '+str(-n if kind=='boundary_plus' else n)
def qualify(emit,run,old_emit=None):
 pins=[digest(p) for p in (emit,run)];c=collections.Counter();env=dict(os.environ);env.pop('DUR_STORAGE_ROOT',None)
 def call(f):
  p=subprocess.run([f],env=env,capture_output=True,timeout=10);assert not p.returncode and not p.stderr,(p.returncode,p.stdout,p.stderr);return p.stdout
 for f in (emit,run):assert call(f)==b'-1\n';c['missing_authority_refusal']+=1
 with tempfile.TemporaryDirectory() as td:
  root=Path(td);env['DUR_STORAGE_ROOT']=td;src=root/'source.dur';program=root/'program.ciba';args=root/'args.ciaa'
  for f in (emit,run):assert call(f)==b'-2\n';c['missing_input_refusal']+=1
  def read_only(f):
   before={p.name:p.read_bytes()for p in root.iterdir()};raw=call(f);assert {p.name:p.read_bytes()for p in root.iterdir()}==before;assert raw.endswith(b'\n0\n'),raw;return raw[:-3].decode()
  edges=[MIN,MIN+1,MIN+49,MIN+50,MIN+51,-100,-2,-1,0,1,2,49,50,51,52,MAX-1,MAX]
  for kind,(source,ops) in CASES.items():
   raw=wire(ops);src.write_text(source);assert read_only(emit)=='CIBA '+raw.hex(),(kind,raw.hex(),read_only(emit));c['manual_canonical_wire_exact']+=1
   program.write_bytes(raw)
   vectors=list(itertools.product(edges,(False,True))) if kind=='lazy' else [(False,),(True,)]if kind=='bool'else [(x,) for x in sorted(set(edges+list(range(0,60))))]
   for av in vectors:
    args.write_bytes(cia(av));want=oracle(kind,av);got=read_only(run);assert got==want,(kind,av,want,got);c['actual_native_observations']+=1
    if want.startswith('TRAP'):c['trap_kind_pc_exact']+=1
    if kind.startswith('boundary')and av==(50,):c['exact_fuel_boundary']+=1
  # The old scanner+wire remains byte-exact for an ordinary root assignment.
  src.write_text('pure int main(int n){mut int x=n;x=x+1;return x;}')
  raw=wire([(21,0),(12,0),(23,1),(12,1),(1,1),(2,0),(25,1),(12,1),(15,1)])
  assert read_only(emit)=='CIBA '+raw.hex()
  if old_emit:
   assert read_only(old_emit)=='CIB9 '+(b'CIB9'+raw[4:]).hex();c['prior_wire_exact']+=1
  invalid=['pure int main(int n){while(n){n=1;}return n;}','pure int main(int n){mut int x=0;while(x<n){}return x;}','pure int main(int n){mut int x=0;while(x<n){int y=1;x=x+y;}return x;}','pure int main(int n){mut int x=0;while(x<n){x=x+1;while(x<n){x=x+1;}}return x;}','pure int main(int n){mut int x=0;while(x<n){return x;}return 0;}','pure int main(int n){int x=0;while(x<n){x=x+1;}return x;}','pure bool main(bool a){mut bool x=a;while(x){x=1;}return x;}']
  for s in invalid:src.write_text(s);assert read_only(emit).startswith('ERR ');c['unsupported_syntax_no_write']+=1
 assert [digest(p) for p in (emit,run)]==pins
 return dict(emit_sha256=pins[0],run_sha256=pins[1],counts=dict(c),proof=False,unexpected=0)
if __name__=='__main__':
 p=argparse.ArgumentParser()
 for n in ('emit','run','report'):p.add_argument('--'+n,type=Path,required=True)
 p.add_argument('--old-emit',type=Path);u=p.parse_args();u.report.write_text(json.dumps(qualify(u.emit.resolve(),u.run.resolve(),u.old_emit.resolve()if u.old_emit else None),indent=2)+'\n')
