#!/usr/bin/env python3
"""Independent hand-encoded canonical CIB9 vectors and actual DUR-native compiler/runner; no bootstrap proof."""
import argparse,collections,hashlib,itertools,json,os,struct,subprocess,tempfile
from pathlib import Path
MIN=-(1<<63);MAX=(1<<63)-1
def digest(f):return hashlib.sha256(f.read_bytes()).hexdigest()
def wire(ops):
 out=b'CIB9'+bytes([len(ops)])
 for op,arg in ops:
  out+=bytes([op])
  if op==1:out+=struct.pack('<q',arg)
  elif op in {5,12,13,14,15,21,22,23,24,25}:out+=bytes([arg])
 return out
def cia(args):return b'CIA9'+bytes([len(args)])+b''.join(bytes([2,int(x)])if type(x)is bool else b'\x01'+struct.pack('<q',x)for x in args)
def div(a,b):return abs(a)//abs(b)*(-1 if (a<0)!=(b<0) else 1)
def oracle(kind,args):
 if kind=='bool':
  a,b=args;return 'RESULT BOOL '+str((not a)==b).lower()
 if kind=='snapshot':
  a,b=args
  if b==0:return 'TRAP division_by_zero 8'
  if a==MIN and b==-1:return 'TRAP overflow 8'
  x=a-div(a,b)
  return 'TRAP overflow 12'if not MIN<=x<=MAX else 'RESULT I64 '+str(x)
 a,b,c=args;x=a+b
 if not MIN<=x<=MAX:return 'TRAP overflow 7'
 if b==0:return 'TRAP division_by_zero '+('13'if c else '17')
 if x==MIN and b==-1:return 'TRAP overflow '+('13'if c else '17')
 q=div(x,b);return 'RESULT I64 '+str(q if c else x-q*b)
CASES={
'branch':('pure int main(int a,int b,bool c){mut int x=a;x=x+b;if(c){return x/b;}else{return x%b;}}',[(21,0),(21,1),(22,2),(12,0),(23,3),(12,3),(12,1),(2,0),(25,3),(12,2),(16,0),(12,3),(12,1),(26,0),(17,0),(12,3),(12,1),(27,0),(18,0),(15,1)]),
'bool':('pure bool main(bool a,bool b){mut bool x=a;x=!x;x=x==b;return x;}',[(22,0),(22,1),(12,0),(24,2),(12,2),(20,0),(25,2),(12,2),(12,1),(6,0),(25,2),(12,2),(15,2)]),
'snapshot':('pure int main(int a,int b){mut int x=a;int y=x;x=x/b;return y-x;}',[(21,0),(21,1),(12,0),(23,2),(12,2),(13,3),(12,2),(12,1),(26,0),(25,2),(12,3),(12,2),(3,0),(15,1)])
}
def qualify(emit,run):
 pins=[digest(f)for f in(emit,run)];counts=collections.Counter();env=dict(os.environ);env.pop('DUR_STORAGE_ROOT',None)
 def call(f,with_storage=False):
  p=subprocess.run([f],env=env,capture_output=True,timeout=10);assert not p.returncode and not p.stderr,(p.returncode,p.stdout,p.stderr);return p.stdout
 for f in (emit,run):assert call(f)==b'-1\n';counts['missing_authority_refusal']+=1
 with tempfile.TemporaryDirectory()as td:
  root=Path(td);env['DUR_STORAGE_ROOT']=td;src=root/'source.dur';program=root/'program.cib9';args=root/'args.cia9'
  for f in (emit,run):assert call(f)==b'-2\n';counts['missing_input_refusal']+=1
  def read_only(f):
   before={p.name:p.read_bytes()for p in root.iterdir()};raw=call(f);assert {p.name:p.read_bytes()for p in root.iterdir()}==before;assert raw.endswith(b'\n0\n'),raw;return raw[:-3].decode()
  edges=[MIN,MIN+1,-999,-2,-1,0,1,2,999,MAX-1,MAX]
  for kind,(source,ops) in CASES.items():
   raw=wire(ops);src.write_text(source);assert read_only(emit)=='CIB9 '+raw.hex(),(kind,raw.hex(),read_only(emit));counts['hand_encoded_canonical_wire_exact']+=1
   program.write_bytes(raw)
   vectors=itertools.product(edges,edges,(False,True))if kind=='branch'else itertools.product((False,True),repeat=2)if kind=='bool'else itertools.product(edges,edges)
   for av in vectors:
    args.write_bytes(cia(av));want=oracle(kind,av);assert read_only(run)==want,(kind,av,want,read_only(run));counts['actual_native_observations']+=1
    if want.startswith('TRAP'):counts['exact_trap_kind_pc']+=1
  # Structural decoder must inspect unselected branches and reject invalid/writable slots.
  src.write_text(CASES['branch'][0]);branchops=CASES['branch'][1]
  for malformed in ([(13 if i==4 else op,arg)for i,(op,arg)in enumerate(branchops)],[(255 if i==17 else op,arg)for i,(op,arg)in enumerate(branchops)],[(op,0 if i==8 else arg)for i,(op,arg)in enumerate(branchops)]):
   program.write_bytes(wire(malformed))
   for c in (True,False):args.write_bytes(cia((42,2,c)));assert read_only(run).startswith('ERR ');counts['malformed_wire_both_branches_refused']+=1
  good=wire(branchops);program.write_bytes(good)
  for raw in (cia((42,2,True))+b'x',cia((42,2,True))[:-1],cia((42,2,True))[:-1]+b'\x02',cia((42,2)),b'CIA8'+cia((42,2,True))[4:]):
   args.write_bytes(raw);assert read_only(run).startswith('ERR args ');counts['malformed_args_refused']+=1
  bad=['pure int main(int a){a=2;return a;}','pure int main(int a){int x=a;x=2;return x;}','pure int main(int a){mut int x=x;return x;}','pure int main(int a,bool b){mut int x=a;x=b;return x;}','pure int main(int a){mut int x=a;int x=2;return x;}']
  for s in bad:src.write_text(s);assert read_only(emit).startswith('ERR ');counts['source_refusals']+=1
 assert [digest(f)for f in(emit,run)]==pins
 return dict(emit_sha256=pins[0],run_sha256=pins[1],counts=dict(counts),proof=False,unexpected=0)
if __name__=='__main__':
 p=argparse.ArgumentParser()
 for n in ('emit','run','report'):p.add_argument('--'+n,type=Path,required=True)
 u=p.parse_args();u.report.write_text(json.dumps(qualify(u.emit.resolve(),u.run.resolve()),indent=2)+'\n')
