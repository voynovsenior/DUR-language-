#!/usr/bin/env python3
"""Independent Pratt parser, canonical CIBA encoding, checked bigint VM."""
import itertools,json,os,re,struct,subprocess,sys,tempfile
from pathlib import Path
MIN,MAX=-(1<<63),(1<<63)-1
OPS={'+':2,'-':3,'*':4,'==':6,'!=':7,'<':8,'<=':9,'>':10,'>=':11,'/':26,'%':27}
PREC={o:(4 if o in ('*','/','%') else 3 if o in ('+','-') else 2 if o in ('<','<=','>','>=') else 1) for o in OPS}
def parse(source):
 t=re.findall(r'==|!=|<=|>=|[A-Za-z_][A-Za-z_0-9]*|[0-9]+|[^\s]',source);i=0;slots={};types=[];ir=[]
 def take():
  nonlocal i
  v=t[i];i+=1;return v
 def eat(v):assert take()==v
 def expr(minp=1):
  a=take()
  if a in ('-','!'):ty=expr(5);assert ty==(1 if a=='-' else 2);ir.append((19 if a=='-' else 20,0))
  elif a=='(':ty=expr();eat(')')
  elif a.isdecimal():ty=1;ir.append((1,int(a)))
  elif a in ('true','false'):ty=2;ir.append((5,int(a=='true')))
  else:slot,ty,_=slots[a];ir.append((12,slot))
  while i<len(t) and t[i] in PREC and PREC[t[i]]>=minp:
   op=take();rhs=expr(PREC[op]+1);assert ty==rhs and (ty==1 or op in ('==','!='));ir.append((OPS[op],0));ty=1 if op in ('+','-','*','/','%') else 2
  return ty
 eat('pure');ret={'int':1,'bool':2}[take()];eat('main');eat('(')
 while t[i]!=')':
  ty={'int':1,'bool':2}[take()];name=take();assert name not in slots;slot=len(slots);slots[name]=(slot,ty,False);types.append(ty);ir.append((20+ty,slot))
  if t[i]!=')':eat(',')
 eat(')');eat('{')
 while t[i] not in ('return','if'):
  if t[i]=='while':
   eat('while');eat('(');ir.append((28,0));assert expr()==2;eat(')');ir.append((29,0));eat('{')
   while t[i]!='}':
    name=take();slot,ty,writable=slots[name];assert writable;eat('=');assert expr()==ty;eat(';');ir.append((25,slot))
   eat('}');ir.append((30,0));continue
  mut=t[i]=='mut'
  if mut:take()
  if t[i] in ('int','bool'):
   ty={'int':1,'bool':2}[take()];name=take();eat('=');assert expr()==ty;eat(';');assert name not in slots
   slot=len(slots);slots[name]=(slot,ty,mut);ir.append(((22 if mut else 12)+ty,slot))
  else:
   name=take();slot,ty,writable=slots[name];assert writable;eat('=');assert expr()==ty;eat(';');ir.append((25,slot))
 if t[i]=='if':
  eat('if');eat('(');assert expr()==2;eat(')');ir.append((16,0));eat('{');eat('return');assert expr()==ret;eat(';');eat('}');ir.append((17,0));eat('else');eat('{');eat('return');assert expr()==ret;eat(';');eat('}');ir.append((18,0))
 else:eat('return');assert expr()==ret;eat(';')
 eat('}');assert i==len(t);ir.append((15,ret));return ir,types
def wire(ir):
 out=b'CIBA'+bytes([len(ir)])
 for op,arg in ir:
  out+=bytes([op])
  if op==1:out+=struct.pack('<q',arg)
  elif op in {5,12,13,14,15,21,22,23,24,25}:out+=bytes([arg])
 return out
def invocation(args):
 return b'CIAA'+bytes([len(args)])+b''.join(bytes([2,int(a)]) if isinstance(a,bool) else bytes([1])+struct.pack('<q',a) for a in args)
def eval_ir(ir,args):
 values=[];stack=[];pc=0;els=next((i for i,(op,_) in enumerate(ir) if op==17),-1);end=next((i for i,(op,_) in enumerate(ir) if op==18),-1)
 loop_head=next((i for i,(op,_) in enumerate(ir) if op==28),-1);loop_end=next((i for i,(op,_) in enumerate(ir) if op==30),-1)
 for _ in range(512):
  assert pc<len(ir)
  op,arg=ir[pc]
  if op==28:pass
  elif op==29:
   if not stack.pop():pc=loop_end+1;continue
  elif op==30:pc=loop_head;continue
  elif op==16:
   if not stack.pop():pc=els+1;continue
  elif op==17:pc=end+1;continue
  elif op==18:pass
  elif op==15:return 'RESULT '+('I64 '+str(stack[0]) if arg==1 else 'BOOL '+str(bool(stack[0])).lower())
  elif op in (21,22):values.append(args[arg])
  elif op==1:stack.append(arg)
  elif op==5:stack.append(bool(arg))
  elif op==12:stack.append(values[arg])
  elif op in (13,14,23,24):values.append(stack.pop())
  elif op==25:values[arg]=stack.pop()
  elif op in (19,20):
   x=stack.pop();v=-x if op==19 else not x
   if op==19 and not MIN<=v<=MAX:return f'TRAP overflow {pc}'
   stack.append(v)
  else:
   y,x=stack.pop(),stack.pop()
   if op in (26,27):
    if y==0:return f'TRAP division_by_zero {pc}'
    if x==MIN and y==-1:return f'TRAP overflow {pc}'
    q=(abs(x)//abs(y))*(-1 if (x<0)!=(y<0) else 1)
    v=q if op==26 else x-q*y
   elif op in (2,3,4):v=x+y if op==2 else x-y if op==3 else x*y
   elif op==6:v=x==y
   elif op==7:v=x!=y
   elif op==8:v=x<y
   elif op==9:v=x<=y
   elif op==10:v=x>y
   elif op==11:v=x>=y
   else:raise AssertionError(op)
   if op in (2,3,4) and not MIN<=v<=MAX:return f'TRAP overflow {pc}'
   stack.append(v)
  pc+=1
 return f'TRAP fuel {pc}'
def main(emit,run,old_emit=None,legacy_reference=None):
 emit,run=Path(emit).resolve(),Path(run).resolve()
 env=dict(os.environ);env.pop("DUR_STORAGE_ROOT",None)
 def call(p):
  r=subprocess.run([p],capture_output=True,check=True,env=env,timeout=10)
  assert not r.stderr,r.stderr;return r.stdout
 c=dict(i64=0,bool=0,overflow=0,division_by_zero=0,fuel=0,canonical_wires=0,prior_wires=0,source_refused=0,malformed_wire=0,malformed_args=0,authority=0,legacy_reference=0,fuel_boundary=0,loop_store_limit=0)
 for p in (emit,run):assert call(p)==b'-1\n';c['authority']+=1
 with tempfile.TemporaryDirectory() as td:
  env['DUR_STORAGE_ROOT']=td;d=Path(td);src=d/'source.dur';program=d/'program.ciba';args=d/'args.ciaa'
  for p in (emit,run):assert call(p)==b'-2\n';c['authority']+=1
  program.write_bytes(b'');assert call(run)==b'-3\n';c['authority']+=1
  def check(p):
   originals=[(f,f.read_bytes()) for f in (src,program,args) if f.exists()];r=call(p);assert all(f.read_bytes()==v for f,v in originals)
   assert r.endswith(b'\n0\n'),r;return r[:-3].decode()
  vs=(MIN,MIN+1,-2,-1,0,1,2,5,10,20,30,40,50,60,100,MAX-1,MAX)
  cases={}
  cases['pure int main(int n){mut int i=0;mut int x=0;while(i<n){x=x+i;i=i+1;}return x;}']=[(n,) for n in vs+tuple(range(0,81))]
  cases['pure int main(int n,int a){mut int i=0;mut int x=a;while(i<n){x=x+1;i=i+1;}return x;}']=list(itertools.product(vs,vs))
  cases['pure int main(int n,int a){mut int i=0;mut int x=a;while(i<n){x=x/(n-i);i=i+1;}return x;}']=list(itertools.product(vs,vs))
  cases['pure int main(int n){mut int x=n;while(x!=0){x=x-1;}return x;}']=[(n,) for n in vs+tuple(range(0,81))]
  cases['pure bool main(bool a){mut bool x=a;while(x){x=!x;}return x;}']=[(False,),(True,)]
  cases['pure int main(int n){mut int x=n;while(x>0){x=x-1;}if(n>0){return x;}else{return 1/0;}}']=[(n,) for n in vs]
  cases['pure int main(int a){mut int x=a;while(true){x=x/0;}return x;}']=[(n,) for n in vs]
  cases['pure int main(int a){mut int x=a;while(true){x=x;}return x;}']=[(n,) for n in vs]
  cases['pure int main(int a){mut int x=a;while(false){x=1/0;}return x;}']=[(n,) for n in vs]
  cases['pure int main(int a){mut int x=a;while(x<3){x=x+1;}x=x*2;return x;}']=[(n,) for n in vs]
  prior=['pure int main(){return 42;}','pure int main(int a,int b){mut int x=a;x=x/b;return x;}','pure bool main(bool a,bool b){if(a){return !b;}else{return b;}}']
  for s,a in zip(prior,[(),(42,1),(True,False)]):cases[s]=[a]
  for s,rows in cases.items():
   ir,_=parse(s);raw=wire(ir);src.write_text(s);got=check(emit);assert got=='CIBA '+raw.hex(),(s,got,raw.hex());c['canonical_wires']+=1
   if old_emit and s in prior:
    old=check(Path(old_emit).resolve());assert old=='CIB9 '+(b'CIB9'+raw[4:]).hex(),(s,old);c['prior_wires']+=1
   program.write_bytes(raw)
   for a in rows:
    args.write_bytes(invocation(a));want=eval_ir(ir,a);got=check(run);assert got==want,(s,a,want,got)
    c[want.split()[1].lower()]+=1
  if legacy_reference:
   s="pure int main(int n){mut int i=0;mut int x=0;while(i<n){x=x+i;i=i+1;}return x;}"
   raw=wire(parse(s)[0]);src.write_text(s);program.write_bytes(raw);args.write_bytes(invocation((10,)))
   assert check(run)=='RESULT I64 45'
   assert call(Path(legacy_reference).resolve())==b'45\n'
   c['legacy_reference']+=1
  # Exact budget boundary: prefix 3 instructions, 50*10 true iteration
  # instructions, final false condition 5, plus load/2 neg/return = 512.
  for expression,want in [('-(-x)','RESULT I64 50'),('-(-(-x))',None)]:
   source='pure int main(int n){mut int x=0;while(x<n){x=x+1;}return '+expression+';}'
   ir,_=parse(source);raw=wire(ir);src.write_text(source)
   assert check(emit)=='CIBA '+raw.hex()
   program.write_bytes(raw);args.write_bytes(invocation((50,)))
   expected=eval_ir(ir,(50,))
   assert expected==(want if want else 'TRAP fuel '+str(len(ir)-1)),(source,expected)
   assert check(run)==expected;c['fuel_boundary']+=1
  for n in (8,9):
   source='pure int main(){mut int x=0;while(false){'+('x=x;'*n)+'}return x;}'
   src.write_text(source)
   if n==8:
    ir,_=parse(source);raw=wire(ir);assert check(emit)=='CIBA '+raw.hex();program.write_bytes(raw);args.write_bytes(invocation(()));assert check(run)=='RESULT I64 0'
   else:assert check(emit)=='ERR loop stores'
   c['loop_store_limit']+=1
  bad=['pure int main(){mut int x=0;while(1){x=x+1;}return x;}','pure int main(){mut int x=0;while(true){}return x;}','pure int main(){mut int x=0;while(true){mut int y=1;}return x;}','pure int main(){int x=0;while(true){x=1;}return x;}','pure int main(){mut int x=0;while(true){x=false;}return x;}','pure int main(){mut int x=0;while(true){while(true){x=1;}}return x;}','pure int main(){mut int x=0;while(false){x=1;}while(false){x=2;}return x;}','pure int main(){mut int x=0;while(true){return x;}return x;}']
  prefix='pure int main(int a){mut int x=a;while(x<3){x=x+1;}return x;}'
  for s in bad+[prefix[:i] for i in range(len(prefix))]:
   src.write_text(s);r=check(emit);assert r.startswith('ERR '),(s,r);c['source_refused']+=1
  def reject(raw,reason):
   program.write_bytes(raw);got=check(run);assert got==reason,(raw.hex(),got,reason);c['malformed_wire']+=1
  good=wire(parse(prefix)[0]);args.write_bytes(invocation((1,)))
  reject(b'CIB9'+good[4:],'ERR wire magic')
  reject(good+b'\0','ERR wire trailing')
  reject(wire([(1,1),(23,0),(28,0),(5,1),(29,0),(30,0),(12,0),(15,1)]),'ERR IR loop')
  reject(wire([(1,1),(23,0),(28,0),(1,1),(29,0),(1,42),(25,0),(30,0),(12,0),(15,1)]),'ERR type 4')
  reject(wire([(1,1),(23,0),(29,0),(12,0),(15,1)]),'ERR IR loop')
  reject(wire([(1,1),(23,0),(28,0),(5,1),(29,0),(1,42),(25,0),(12,0),(15,1)]),'ERR IR loop')
  reject(wire([(1,1),(23,0),(28,0),(5,1),(29,0),(28,0),(1,42),(25,0),(30,0),(12,0),(15,1)]),'ERR IR loop')
  reject(wire([(1,1),(23,0),(28,0),(1,42),(25,0),(5,1),(29,0),(1,42),(25,0),(30,0),(12,0),(15,1)]),'ERR IR loop')
  reject(wire([(1,1),(13,0),(28,0),(5,1),(29,0),(1,42),(25,0),(30,0),(12,0),(15,1)]),'ERR IR immutable')
  reject(wire([(1,1),(23,0),(28,0),(5,1),(29,0),(1,42),(23,1),(30,0),(12,0),(15,1)]),'ERR IR loop')
  for i in range(len(good)):
   program.write_bytes(good[:i]);r=check(run);assert r.startswith('ERR '),(i,r);c['malformed_wire']+=1
  program.write_bytes(good);a=invocation((1,))
  for raw in [b'CIA9'+a[4:],a+b'\0',a[:4]+b'\0'+a[5:],a[:5]+b'\2'+a[6:]]+[a[:i] for i in range(len(a))]:
   args.write_bytes(raw);assert check(run).startswith('ERR args ');c['malformed_args']+=1
 print(c)
if __name__=='__main__':main(*sys.argv[1:])
