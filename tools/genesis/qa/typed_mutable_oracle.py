#!/usr/bin/env python3
"""Independent Pratt parser, canonical CIB9 encoding, checked bigint VM."""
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
 out=b'CIB9'+bytes([len(ir)])
 for op,arg in ir:
  out+=bytes([op])
  if op==1:out+=struct.pack('<q',arg)
  elif op in {5,12,13,14,15,21,22,23,24,25}:out+=bytes([arg])
 return out
def invocation(args):
 return b'CIA9'+bytes([len(args)])+b''.join(bytes([2,int(a)]) if isinstance(a,bool) else bytes([1])+struct.pack('<q',a) for a in args)
def eval_ir(ir,args):
 values=[];stack=[];pc=0;els=next((i for i,(op,_) in enumerate(ir) if op==17),-1);end=next((i for i,(op,_) in enumerate(ir) if op==18),-1)
 while pc<len(ir):
  op,arg=ir[pc]
  if op==16:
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
 raise AssertionError('no return')
def main(emit,run,old_emit=None,rust_baseline=None):
 emit,run=Path(emit).resolve(),Path(run).resolve()
 env=dict(os.environ);env.pop("DUR_STORAGE_ROOT",None)
 def call(p):
  r=subprocess.run([p],capture_output=True,check=True,env=env,timeout=10)
  assert not r.stderr,r.stderr;return r.stdout
 counters=dict(i64=0,bool=0,overflow=0,division_by_zero=0,canonical_wires=0,prior_wires=0,source_refused=0,malformed_wire=0,malformed_args=0,authority=0,rust_baseline=0)
 for p in (emit,run):assert call(p)==b'-1\n';counters['authority']+=1
 with tempfile.TemporaryDirectory() as td:
  env['DUR_STORAGE_ROOT']=td;d=Path(td);src=d/'source.dur';program=d/'program.cib9';args=d/'args.cia9'
  for p in (emit,run):assert call(p)==b'-2\n';counters['authority']+=1
  program.write_bytes(b'');assert call(run)==b'-3\n';counters['authority']+=1
  def check(p):
   originals=[(f,f.read_bytes()) for f in (src,program,args) if f.exists()];r=call(p);assert all(f.read_bytes()==v for f,v in originals)
   assert r.endswith(b'\n0\n'),r;return r[:-3].decode()
  vals=(MIN,MIN+1,-100,-2,-1,0,1,2,100,MAX-1,MAX)
  cases={}
  for op in ('/','%','+','-','*'):
   cases[f'pure int main(int a,int b){{mut int x=a;x=x{op}b;return x;}}']=list(itertools.product(vals,vals))
  cases['pure int main(int a,int b){mut int x=a;x=x/b;x=x+1;return x;}']=list(itertools.product(vals,vals))
  cases['pure int main(int a,int b,bool c){mut int x=a;x=x+1;if(c){return x/b;}else{return x%b;}}']=list(itertools.product(vals,vals,(False,True)))
  cases['pure int main(int a,int b,bool c){mut int x=a;if(c){return x;}else{return b/0;}}']=list(itertools.product(vals,vals,(False,True)))
  cases['pure bool main(bool a,bool b){mut bool x=a;x=!x;x=x==b;return x;}']=list(itertools.product((False,True),repeat=2))
  cases['pure int main(int a,int b){mut int x=a;mut int y=b;x=x+y;y=x-y;return y;}']=list(itertools.product(vals,vals))
  cases['pure int main(int a,int b){mut int x=a;x=(x+b)/2%3;return x;}']=list(itertools.product(vals,vals))
  cases['pure int main(int a,int b){return a/b%b;}']=list(itertools.product(vals,vals))
  prior=['pure int main(){return 42;}','pure int main(int a,int b){int x=a+b;return x;}','pure bool main(bool a,bool b){if(a){return !b;}else{return b;}}']
  for s,a in zip(prior,[(),(42,1),(True,False)]):cases[s]=[a]
  for s,rows in cases.items():
   ir,_=parse(s);raw=wire(ir);src.write_text(s);got=check(emit);assert got=='CIB9 '+raw.hex(),(s,got,raw.hex());counters['canonical_wires']+=1
   if old_emit and s in prior:
    old=check(Path(old_emit).resolve());assert old=='CIB5 '+(b'CIB5'+raw[4:]).hex(),(s,old);counters['prior_wires']+=1
   program.write_bytes(raw)
   baseline_file=d/'baseline.dur'
   if rust_baseline:baseline_file.write_text(s.replace(' main(',' f(',1)+'int main(){return 0;}')
   for a in rows:
    args.write_bytes(invocation(a));want=eval_ir(ir,a);got=check(run);assert got==want,(s,a,want,got)
    counters[want.split()[1].lower()]+=1
    if rust_baseline:
     cmd=[rust_baseline,'typed','run',str(baseline_file),'--function','f']
     for v in a:cmd+=['--arg',str(v).lower()]
     result=json.loads(subprocess.check_output(cmd,timeout=10))
     if want.startswith('TRAP'):assert result['trap']['kind']==want.split()[1],(s,a,want,result)
     elif want.startswith('RESULT I64'):assert result['value']=={'int':want.split()[2]},(s,a,want,result)
     else:assert result['value']=={'bool':want.split()[2]=='true'},(s,a,want,result)
     counters['rust_baseline']+=1
  bad=['pure int main(int a){a=42;return a;}','pure int main(){int x=1;x=2;return x;}','pure int main(){missing=2;return 0;}','pure int main(){mut int x=true;return x;}','pure int main(){mut int x=1;x=false;return x;}','pure bool main(){mut bool x=true;x=1;return x;}','pure int main(){mut int x=x;return x;}','pure int main(){mut int x=1;if(true){x=2;return x;}else{return 0;}}','pure int main(){return true/false;}','pure int main(){mut int x=1;mut int x=2;return x;}']
  prefix='pure int main(int a){mut int x=a;x=x/2;return x;}'
  for s in bad+[prefix[:i] for i in range(len(prefix))]:
   src.write_text(s);r=check(emit);assert r.startswith('ERR '),(s,r);counters['source_refused']+=1
  def reject(raw,reason):
   program.write_bytes(raw);got=check(run);assert got==reason,(raw.hex(),got,reason);counters['malformed_wire']+=1
  good=wire(parse('pure int main(int a){mut int x=a;x=x+1;return x;}')[0]);args.write_bytes(invocation((1,)))
  reject(b'CIB5'+good[4:],'ERR wire magic')
  reject(good+b'\0','ERR wire trailing')
  reject(wire([(21,0),(1,42),(25,0),(12,0),(15,1)]),'ERR IR immutable')
  reject(wire([(1,1),(23,0),(5,1),(25,0),(12,0),(15,1)]),'ERR type 3')
  reject(wire([(1,42),(25,0),(12,0),(15,1)]),'ERR IR store')
  reject(wire([(1,1),(13,0),(1,42),(25,0),(12,0),(15,1)]),'ERR IR immutable')
  reject(wire([(5,1),(5,0),(26,0),(15,1)]),'ERR type 2')
  reject(wire([(5,1),(5,0),(27,0),(15,1)]),'ERR type 2')
  reject(wire([(1,1),(23,0),(5,1),(16,0),(1,42),(25,0),(12,0),(17,0),(12,0),(18,0),(15,1)]),'ERR IR store')
  for i in range(len(good)):
   program.write_bytes(good[:i]);r=check(run);assert r.startswith('ERR '),(i,r);counters['malformed_wire']+=1
  program.write_bytes(good);a=invocation((1,))
  for raw in [b'CIA5'+a[4:],a+b'\0',a[:4]+b'\0'+a[5:],a[:5]+b'\2'+a[6:]]+[a[:i] for i in range(len(a))]:
   args.write_bytes(raw);assert check(run).startswith('ERR args ');counters['malformed_args']+=1
 print(counters)
if __name__=='__main__':main(*sys.argv[1:])
