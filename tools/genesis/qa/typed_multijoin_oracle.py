#!/usr/bin/env python3
"""Independent Pratt parser, canonical CIBD encoding, checked bigint VM."""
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
 def stores():
  while t[i]!='}':
   name=take();slot,ty,writable=slots[name];assert writable;eat('=');assert expr()==ty;eat(';');ir.append((25,slot))
 def root_terminal_if():
  depth=0
  for j in range(i+1,len(t)):
   if t[j]=='(':depth+=1
   elif t[j]==')':
    depth-=1
    if depth==0:return t[j+1:j+3]==['{','return']
  return False
 def join_after_condition():
  ir.append((33,0));stores();eat('}');eat('else');eat('{');ir.append((34,0));stores();eat('}');ir.append((35,0))
 while t[i]!='return' and not (t[i]=='if' and root_terminal_if()):
  if t[i]=='if':
   eat('if');eat('(');assert expr()==2;eat(')');eat('{');join_after_condition();continue
  if t[i]=='while':
   eat('while');eat('(');ir.append((28,0));assert expr()==2;eat(')');ir.append((29,0));eat('{')
   while t[i]!='}':
    if t[i]=='if':
     eat('if');eat('(');assert expr()==2;eat(')');eat('{')
     if t[i] in ('break','continue') and t[i+1]==';':
      control=take();eat(';');eat('}');ir.append((31 if control=='break' else 32,0))
     else:join_after_condition()
    elif t[i] in ('break','continue') and t[i+1]==';':
     control=take();eat(';');ir.extend([(5,1),(31 if control=='break' else 32,0)])
    else:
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
 out=b'CIBD'+bytes([len(ir)])
 for op,arg in ir:
  out+=bytes([op])
  if op==1:out+=struct.pack('<q',arg)
  elif op in {5,12,13,14,15,21,22,23,24,25}:out+=bytes([arg])
 return out
def invocation(args):
 return b'CIAD'+bytes([len(args)])+b''.join(bytes([2,int(a)]) if isinstance(a,bool) else bytes([1])+struct.pack('<q',a) for a in args)
def eval_ir(ir,args):
 values=[];stack=[];pc=0;els=next((i for i,(op,_) in enumerate(ir) if op==17),-1);end=next((i for i,(op,_) in enumerate(ir) if op==18),-1)
 loop_head=next((i for i,(op,_) in enumerate(ir) if op==28),-1);loop_end=next((i for i,(op,_) in enumerate(ir) if op==30),-1)
 join_else=next((i for i,(op,_) in enumerate(ir) if op==34),-1);join_end=next((i for i,(op,_) in enumerate(ir) if op==35),-1)
 for _ in range(512):
  assert pc<len(ir)
  op,arg=ir[pc]
  if op==28:pass
  elif op==29:
   if not stack.pop():pc=loop_end+1;continue
  elif op==30:pc=loop_head;continue
  elif op in (31,32):
   if stack.pop():pc=loop_end+1 if op==31 else loop_head;continue
  elif op==33:
   if not stack.pop():pc=next(j for j in range(pc+1,len(ir)) if ir[j][0]==34)+1;continue
  elif op==34:pc=next(j for j in range(pc+1,len(ir)) if ir[j][0]==35)+1;continue
  elif op==35:pass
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
 c=dict(i64=0,bool=0,overflow=0,division_by_zero=0,fuel=0,canonical_wires=0,prior_wires=0,source_refused=0,malformed_wire=0,malformed_args=0,authority=0,join_limit=0,legacy_reference=0)
 for p in (emit,run):assert call(p)==b'-1\n';c['authority']+=1
 with tempfile.TemporaryDirectory() as td:
  env['DUR_STORAGE_ROOT']=td;d=Path(td);src=d/'source.dur';program=d/'program.cibd';args=d/'args.ciad'
  for p in (emit,run):assert call(p)==b'-2\n';c['authority']+=1
  program.write_bytes(b'');assert call(run)==b'-3\n';c['authority']+=1
  def check(p):
   originals=[(f,f.read_bytes()) for f in (src,program,args) if f.exists()];r=call(p);assert all(f.read_bytes()==v for f,v in originals)
   assert r.endswith(b'\n0\n'),r;return r[:-3].decode()
  vs=(MIN,MIN+1,-2,-1,0,1,2,3,5,10,20,30,40,50,100,MAX-1,MAX)
  cases={}
  cases['pure int main(int a,bool b){mut int x=a;if(b){x=x+1;}else{x=x-1;}return x;}']=list(itertools.product(vs,(False,True)))
  cases['pure int main(int a,bool b){mut int x=a;if(b){x=x+1;}else{x=x/0;}return x+1;}']=list(itertools.product(vs,(False,True)))
  cases['pure int main(int a,int b,bool c){mut int x=a;mut int y=b;if(c){x=x+y;y=x-y;}else{x=x-y;y=x+y;}return y;}']=list(itertools.product(vs,vs,(False,True)))
  cases['pure bool main(bool a,bool b){mut bool x=a;if(b){x=!x;}else{x=x==b;}return x;}']=list(itertools.product((False,True),repeat=2))
  cases['pure int main(int n){mut int i=0;mut int x=0;while(i<n){if(i%2==0){x=x+1;}else{x=x+2;}i=i+1;}return x;}']=[(n,) for n in vs+tuple(range(0,51))]
  cases['pure int main(int n,int a){mut int i=0;mut int x=a;while(i<n){if(i%2==0){x=x+1;}else{x=x-1;}i=i+1;}return x;}']=list(itertools.product(vs,vs))
  cases['pure int main(int n){mut int i=0;mut int x=0;while(i<n){i=i+1;if(i==2){continue;}if(i==5){break;}if(i%2==0){x=x+1;}else{x=x+2;}}return x;}']=[(n,) for n in vs]
  cases['pure int main(int a,bool b){mut int x=a;if(b){x=x+1;}else{x=x-1;}if(x>0){return x;}else{return 42;}}']=list(itertools.product(vs,(False,True)))
  cases['pure int main(int a,bool b){mut int x=a;if(b){x=1;}else{x=0;}while(x<3){x=x+1;}return x;}']=list(itertools.product(vs,(False,True)))
  cases['pure int main(int a,bool b,bool c){mut int x=a;if(b){x=x+1;}else{x=x-1;}if(c){x=x*2;}else{x=x/2;}return x;}']=list(itertools.product(vs,(False,True),(False,True)))
  cases['pure int main(int n){mut int x=0;mut int i=0;while(i<n){if(i%2==0){x=x+1;}else{x=x+2;}if(i%3==0){x=x+4;}else{x=x+1;}i=i+1;}return x;}']=[(n,) for n in vs+tuple(range(0,51))]
  cases['pure int main(int n,bool b){mut int x=0;mut int i=0;if(b){x=1;}else{x=2;}while(i<n){if(i%2==0){x=x+1;}else{x=x-1;}i=i+1;}return x;}']=list(itertools.product(vs,(False,True)))
  prior=['pure int main(){return 42;}','pure int main(int n){mut int x=0;while(x<n){x=x+1;}return x;}','pure int main(int n){mut int x=0;while(x<n){if(x==3){break;}x=x+1;}return x;}','pure int main(bool a){if(a){return 1;}else{return 2;}}']
  for s,a in zip(prior,[(),(42,),(42,),(False,)]):cases[s]=[a]
  for s,rows in cases.items():
   ir,_=parse(s);raw=wire(ir);src.write_text(s);got=check(emit);assert got=='CIBD '+raw.hex(),(s,got,raw.hex());c['canonical_wires']+=1
   if old_emit and sum(op==33 for op,_ in ir)<=1:
    old=check(Path(old_emit).resolve());assert old=='CIBC '+(b'CIBC'+raw[4:]).hex(),(s,old);c['prior_wires']+=1
   program.write_bytes(raw)
   for a in rows:
    args.write_bytes(invocation(a));want=eval_ir(ir,a);got=check(run);assert got==want,(s,a,want,got)
    c[want.split()[1].lower()]+=1
  if legacy_reference:
   source='pure int main(int n){mut int x=0;mut int i=0;while(i<n){if(i%2==0){x=x+1;}else{x=x+2;}if(i%3==0){x=x+4;}else{x=x+1;}i=i+1;}return x;}'
   ir,_=parse(source);raw=wire(ir);src.write_text(source);assert check(emit)=='CIBD '+raw.hex()
   program.write_bytes(raw);args.write_bytes(invocation((10,)))
   assert check(run)=='RESULT I64 37'
   assert call(Path(legacy_reference).resolve())==b'37\n'
   c['legacy_reference']+=1
  for n in (4,5):
   source='pure int main(){mut int x=0;if(true){'+('x=x;'*n)+'}else{x=1;}return x;}'
   src.write_text(source)
   if n==4:
    ir,_=parse(source);raw=wire(ir);assert check(emit)=='CIBD '+raw.hex();program.write_bytes(raw);args.write_bytes(invocation(()));assert check(run)=='RESULT I64 0'
   else:assert check(emit)=='ERR join stores'
   c['join_limit']+=1
  bad=['pure int main(){mut int x=0;if(1){x=1;}else{x=2;}return x;}','pure int main(){mut int x=0;if(true){}else{x=2;}return x;}','pure int main(){mut int x=0;if(true){x=1;}else{}return x;}','pure int main(){mut int x=0;if(true){x=1;}return x;}','pure int main(){int x=0;if(true){x=1;}else{x=2;}return x;}','pure int main(){mut int x=0;if(true){x=false;}else{x=2;}return x;}','pure int main(){mut int x=0;if(true){if(true){x=1;}else{x=2;}}else{x=2;}return x;}','pure int main(){mut int x=0;if(true){x=1;}else{x=2;}if(true){x=3;}else{x=4;}if(true){x=5;}else{x=6;}return x;}','pure int main(){mut int x=0;while(true){if(true){x=1;break;}else{x=2;}}return x;}']
  prefix='pure int main(int a){mut int x=a;if(x>0){x=x+1;}else{x=x-1;}return x;}'
  for s in bad+[prefix[:i] for i in range(len(prefix))]:
   src.write_text(s);r=check(emit);assert r.startswith('ERR '),(s,r);c['source_refused']+=1
  def reject(raw,reason):
   program.write_bytes(raw);got=check(run);assert got==reason,(raw.hex(),got,reason);c['malformed_wire']+=1
  three='pure int main(){mut int x=0;if(true){x=1;}else{x=2;}if(true){x=3;}else{x=4;}if(true){x=5;}else{x=6;}return x;}'
  assert (len(parse(three)[0])<=80)
  reject(wire(parse(three)[0]),'ERR IR join')
  good=wire(parse(prefix)[0]);args.write_bytes(invocation((1,)))
  reject(b'CIBC'+good[4:],'ERR wire magic')
  reject(good+b'\0','ERR wire trailing')
  reject(wire([(1,1),(23,0),(1,1),(33,0),(1,42),(25,0),(34,0),(1,43),(25,0),(35,0),(12,0),(15,1)]),'ERR type 3')
  reject(wire([(1,1),(23,0),(5,0),(33,0),(1,42),(25,0),(34,0),(1,43),(25,0),(12,0),(15,1)]),'ERR IR join')
  reject(wire([(1,1),(23,0),(5,0),(33,0),(34,0),(1,43),(25,0),(35,0),(12,0),(15,1)]),'ERR IR join')
  reject(wire([(1,1),(23,0),(5,0),(33,0),(1,42),(25,0),(34,0),(35,0),(12,0),(15,1)]),'ERR IR join')
  reject(wire([(1,1),(23,0),(5,0),(33,0),(5,1),(31,0),(34,0),(1,43),(25,0),(35,0),(12,0),(15,1)]),'ERR IR join')
  reject(wire([(1,1),(23,0),(5,0),(33,0),(5,1),(25,0),(34,0),(1,43),(25,0),(35,0),(12,0),(15,1)]),'ERR type 5')
  reject(wire([(1,1),(13,0),(5,0),(33,0),(1,42),(25,0),(34,0),(1,43),(25,0),(35,0),(12,0),(15,1)]),'ERR IR immutable')
  for i in range(len(good)):
   program.write_bytes(good[:i]);r=check(run);assert r.startswith('ERR '),(i,r);c['malformed_wire']+=1
  program.write_bytes(good);a=invocation((1,))
  for raw in [b'CIAB'+a[4:],a+b'\0',a[:4]+b'\0'+a[5:],a[:5]+b'\2'+a[6:]]+[a[:i] for i in range(len(a))]:
   args.write_bytes(raw);assert check(run).startswith('ERR args ');c['malformed_args']+=1
 print(c)
if __name__=='__main__':main(*sys.argv[1:])
