"""Independent CIG4 wire construction and metered CIB5 oracle."""
import itertools,os,struct,subprocess,sys,tempfile
from pathlib import Path
from typed_entry_oracle import oracle,encode,args_wire
from typed_graph_meter_oracle import execution
def model(stages,helpers,arguments,budget):
 state=list(arguments);used=0
 for i,(target,kind,slots) in enumerate(stages):
  h=helpers[target];vals=tuple(state[j] for j in slots)
  hop=0
  while h[:4] in (b'CIW1',b'CIW2'):
   branch=h.startswith(b'CIW2')
   if used==budget:return f'STAGE {i} FUEL '+('branch wrapper' if branch else 'wrapper')+(f' {hop}' if hop else '')+f' FUEL {used}'
   assert hop<2;hop+=1;used+=1;n=h[4];off=n+6
   if branch:
    selector=h[n+6];off=n+7
    if not vals[selector]:off+=2+h[off+1]
   leaf=h[off];arity=h[off+1]
   vals=tuple(vals[j] for j in h[off+2:off+2+arity]);h=helpers[leaf]
  path,terminal,v=execution(h,vals)
  if budget-used<len(path):return f'STAGE {i} FUEL exhausted {path[budget-used]} FUEL {budget}'
  used+=len(path)
  if v is None:return f'STAGE {i} {terminal} FUEL {used}'
  state.append(v)
 return f'{terminal} FUEL {used}'
def run(emit,meter,reference,old_emit):
 emit,meter,reference,old_emit=[Path(x).resolve() for x in (emit,meter,reference,old_emit)]
 env=dict(os.environ);env.pop("DUR_STORAGE_ROOT",None)
 def call(p):
  r=subprocess.run([p],capture_output=True,check=True,env=env,timeout=10)
  assert not r.stderr,r.stderr
  return r.stdout
 cases=[
 ([1],[(0,1,[0])],["pure int inc(int a){return a+1;}"],"pure int main(int a){return inc(a);}"),
 ([1],[(0,1,[0]),(0,1,[1]),(0,1,[2]),(0,1,[3])],["pure int inc(int a){return a+1;}"],"pure int main(int a){int b=inc(a);int c=inc(b);int d=inc(c);return inc(d);}"),
 ([1],[(1,1,[0]),(0,1,[1]),(1,1,[2])],["pure int twice(int a){return a*2;}","pure int up(int a){return a+1;}"],"pure int main(int a){int b=up(a);int c=twice(b);return up(c);}"),
 ([1,2],[(0,2,[0]),(1,1,[2,0]),(1,1,[1,3])],["pure bool neg(int a){return a<0;}","pure int adjust(bool a,int b){if(a){return b-1;}else{return b+1;}}"],"pure int main(int a,bool b){bool c=neg(a);int d=adjust(c,a);return adjust(b,d);}"),
 ([2],[(0,2,[0]),(1,2,[1]),(2,2,[2])],["pure bool flip(bool a){return !a;}","pure bool same(bool a){return a==true;}","pure bool inv(bool a){return !a;}"],"pure bool main(bool a){bool b=flip(a);bool c=same(b);return inv(c);}"),
 ([1],[(0,1,[0])],["pure int plus(int a){return a+1;}","pure int idle(int b){return b*2;}"],"pure int main(int a){return plus(a);}"),
 ]
 cases += [
 ([1],[(0,1,[0]),(1,1,[1])],["pure int inc(int a){return a+1;}","pure int twice(int a){return a*2;}"],"pure int main(int a){return twice(inc(a));}"),
 ([1],[(0,1,[0]),(1,1,[1]),(0,1,[2])],["pure int inc(int a){return a+1;}","pure int twice(int a){return a*2;}"],"pure int main(int a){int b=inc(a);return inc(twice(b));}"),
 ([1,1],[(0,2,[0,1]),(1,2,[2])],["pure bool lt(int a,int b){return a<b;}","pure bool inv(bool a){return !a;}"],"pure bool main(int a,int b){return inv(lt(a,b));}"),
 ([2],[(0,2,[]),(1,2,[1])],["pure bool yes(){return true;}","pure bool inv(bool a){return !a;}"],"pure bool main(bool a){return inv(yes());}"),
 ([1],[(0,1,[0]),(0,1,[1])],["pure int inc(int a){return a+1;}"],"pure int main(int a){return inc(inc(a));}")
 ]
 cases += [
 ([1],[(0,1,[0]),(1,1,[1]),(0,1,[2])],["pure int inc(int a){return a+1;}","pure int twice(int a){return a*2;}"],"pure int main(int a){int b=twice(inc(a));return inc(b);}"),
 ([1],[(0,1,[0]),(1,1,[1]),(0,1,[2]),(1,1,[3])],["pure int inc(int a){return a+1;}","pure int twice(int a){return a*2;}"],"pure int main(int a){int b=twice(inc(a));return twice(inc(b));}"),
 ([1,1],[(0,2,[0,1]),(1,2,[2]),(2,1,[3,0])],["pure bool lt(int a,int b){return a<b;}","pure bool inv(bool a){return !a;}","pure int pick(bool a,int b){if(a){return b-1;}else{return b+1;}}"],"pure int main(int a,int b){bool c=inv(lt(a,b));return pick(c,a);}"),
 ([1],[(0,1,[0]),(0,1,[1]),(0,1,[0]),(1,1,[2,3])],["pure int inc(int a){return a+1;}","pure int add(int a,int b){return a+b;}"],"pure int main(int a){int b=inc(inc(a));int c=inc(a);return add(b,c);}"),
 ([1,2],[(0,2,[1]),(0,2,[2]),(1,1,[3,0])],["pure bool inv(bool b){return !b;}","pure int pick(bool a,int b){if(a){return b-1;}else{return b+1;}}"],"pure int main(int a,bool b){bool c=inv(inv(b));return pick(c,a);}"),
 ]
 cases += [
 ([1,1],[(1,1,[0,1])],["pure int sub(int a,int b){return a-b;}",("pure int flip(int a,int b){return sub(b,a);}",[2,1,1,1,0,2,1,0])],"pure int main(int a,int b){return flip(a,b);}"),
 ([1,1],[(0,1,[0,1]),(0,1,[2,0])],[("pure int flip(int a,int b){return sub(b,a);}",[2,1,1,1,1,2,1,0]),"pure int sub(int a,int b){return a-b;}"],"pure int main(int a,int b){int c=flip(a,b);return flip(c,a);}"),
 ([2],[(1,2,[0])],["pure bool yes(){return true;}",("pure bool get(bool a){return yes();}",[1,2,2,0,0])],"pure bool main(bool a){return get(a);}"),
 ([1],[(1,1,[0]),(0,1,[1,0])],["pure int sub(int a,int b){return a-b;}",("pure int copy(int a){return sub(a,a);}",[1,1,1,0,2,0,0])],"pure int main(int a){int b=copy(a);return sub(b,a);}"),
 ]
 cases += [
 ([1,1],[(2,1,[0,1])],["pure int sub(int a,int b){return a-b;}",("pure int flip(int a,int b){return sub(b,a);}",[2,1,1,1,0,2,1,0]),("pure int pass(int a,int b){return flip(a,b);}",[2,1,1,1,1,2,0,1])],"pure int main(int a,int b){return pass(a,b);}"),
 ([1,1],[(0,1,[0,1]),(1,1,[2,0])],[("pure int pass(int a,int b){return flip(a,b);}",[2,1,1,1,1,2,0,1]),("pure int flip(int a,int b){return sub(b,a);}",[2,1,1,1,2,2,1,0]),"pure int sub(int a,int b){return a-b;}"],"pure int main(int a,int b){int c=pass(a,b);return flip(c,a);}"),
 ([1],[(2,1,[0])],["pure int sub(int a,int b){return a-b;}",("pure int dup(int a){return sub(a,a);}",[1,1,1,0,2,0,0]),("pure int pass(int a){return dup(a);}",[1,1,1,1,1,0])],"pure int main(int a){return pass(a);}"),
 ([2],[(2,2,[0])],["pure bool yes(){return true;}",("pure bool get(bool a){return yes();}",[1,2,2,0,0]),("pure bool pass(bool a){return get(a);}",[1,2,2,1,1,0])],"pure bool main(bool a){return pass(a);}"),
 ([1,1],[(1,1,[0,1]),(2,1,[2,0])],["pure int sub(int a,int b){return a-b;}",("pure int flip(int a,int b){return sub(b,a);}",[2,1,1,1,0,2,1,0]),("pure int pass(int a,int b){return sub(a,b);}",[2,1,1,1,0,2,0,1])],"pure int main(int a,int b){int c=flip(a,b);return pass(c,a);}"),
 ]
 cases += [
 ([2,1],[(2,1,[0,1])],["pure int inc(int a){return a+1;}","pure int dec(int a){return a-1;}",("pure int pick(bool b,int a){if(b){return inc(a);}else{return dec(a);}}",[2,2,1,1,0,0,1,1,1,1,1],"branch")],"pure int main(bool b,int a){return pick(b,a);}"),
 ([2,1,1],[(1,1,[0,1,2])],["pure int sub(int a,int b){return a-b;}",("pure int pick(bool b,int a,int c){if(b){return sub(a,c);}else{return sub(c,a);}}",[3,2,1,1,1,0,0,2,1,2,0,2,2,1],"branch")],"pure int main(bool b,int a,int c){return pick(b,a,c);}"),
 ([2],[(2,2,[0])],["pure bool yes(){return true;}","pure bool no(){return false;}",("pure bool pick(bool b){if(b){return yes();}else{return no();}}",[1,2,2,0,0,0,1,0],"branch")],"pure bool main(bool b){return pick(b);}"),
 ([2,1],[(1,1,[0,1]),(1,1,[0,2])],[("pure int dec(int a){return a-1;}"),("pure int pick(bool b,int a){if(b){return dec(a);}else{return dec(a);}}",[2,2,1,1,0,0,1,1,0,1,1],"branch")],"pure int main(bool b,int a){int r=pick(b,a);return pick(b,r);}"),
 ]
 cases += [
 ([2,1],[(2,1,[0,1])],["pure int dec(int a){return a-1;}",("pure int pass(int a){return dec(a);}",[1,1,1,0,1,0]),("pure int pick(bool b,int a){if(b){return pass(a);}else{return dec(a);}}",[2,2,1,1,0,1,1,1,0,1,1],"branch")],"pure int main(bool b,int a){return pick(b,a);}"),
 ([2,1],[(2,1,[0,1])],["pure int dec(int a){return a-1;}",("pure int pick(bool b,int a){if(b){return dec(a);}else{return dec(a);}}",[2,2,1,1,0,0,1,1,0,1,1],"branch"),("pure int pass(bool b,int a){return pick(b,a);}",[2,2,1,1,1,2,0,1])],"pure int main(bool b,int a){return pass(b,a);}"),
 ([1,2],[(0,1,[0,1])],[("pure int pass(int a,bool b){return pick(b,a);}",[2,1,2,1,1,2,1,0]),("pure int pick(bool b,int a){if(b){return neg(a);}else{return neg(a);}}",[2,2,1,1,0,2,1,1,2,1,1],"branch"),"pure int neg(int a){return -a;}"],"pure int main(int a,bool b){return pass(a,b);}"),
 ([2,1],[(2,1,[0,1]),(2,1,[0,2])],["pure int dec(int a){return a-1;}",("pure int pass(int a){return dec(a);}",[1,1,1,0,1,0]),("pure int pick(bool b,int a){if(b){return pass(a);}else{return dec(a);}}",[2,2,1,1,0,1,1,1,0,1,1],"branch")],"pure int main(bool b,int a){int r=pick(b,a);return pick(b,r);}"),
 ]
 counts=dict(prior=0,results=0,overflow=0,fuel=0,canonical=0,rejected=0,scope=0,reference=0)
 def helper_wire(text):
  if isinstance(text,tuple):return (b'CIW2' if len(text)==3 else b'CIW1')+bytes(text[1])
  sig=text.split('(',1)[1].split(')',1)[0].split(',')
  n=text.split('(',1)[0].split()[-1]
  source=text.replace(n+'(','main(',1).encode()
  return encode(oracle(source,tuple(False if x.startswith('bool ') else 0 for x in sig if x)))
 for p in (emit,meter):assert call(p)==b'-1\n';counts['scope']+=1
 with tempfile.TemporaryDirectory() as td:
  env["DUR_STORAGE_ROOT"]=td;d=Path(td)
  src,pr,args,fuel=[d/x for x in ("source.dur","program.cig4","args.cja4","fuel.cjf4")]
  for p in (emit,meter):assert call(p)==b'-2\n';counts['scope']+=1
  def check(p):
   saved=[(f,f.read_bytes()) for f in (src,pr,args,fuel) if f.exists()]
   result=call(p)
   assert all(f.read_bytes()==v for f,v in saved)
   assert result.endswith(b'\n0\n'),result
   return result[:-3].decode()
  vs=(-2**63,-10,-1,0,1,7,8,10,2**63-2,2**63-1)
  for index,(kinds,stages,sources,main) in enumerate(cases):
   helpers=[helper_wire(s) for s in sources]
   raw=b'CIG4'+bytes([len(kinds),*kinds,stages[-1][1],len(helpers),len(stages)])+b''.join(bytes([t,k,len(sl),*sl]) for t,k,sl in stages)+b''.join(struct.pack('<H',len(h))+h for h in helpers)
   texts=[x[0] if isinstance(x,tuple) else x for x in sources]
   for whole in ('\n'.join(texts+[main]),main+'\n'+'\n'.join(texts)):
    src.write_text(whole);got=check(emit);assert got=='CIG4 '+raw.hex(),(whole,got,raw.hex());counts['canonical']+=1
    if index<29:
     assert check(old_emit)=='CIG3 '+(b'CIG3'+raw[4:]).hex();counts['prior']+=1
   pr.write_bytes(raw)
   for values in itertools.product(*(vs if k==1 else (False,True) for k in kinds)):
    args.write_bytes(b'CJA4'+args_wire(values)[4:])
    full=model(stages,helpers,values,320);spent=int(full.rsplit(' ',1)[1])
    for budget in set(range(spent+2))|{320}:
     fuel.write_bytes(b'CJF4'+struct.pack('<H',budget))
     want=model(stages,helpers,values,budget)
     got=check(meter);assert got==want,(values,budget,got,want)
     counts['fuel' if 'exhausted' in want else 'overflow' if 'overflow' in want else 'results']+=1
  bad=[
  'pure int main(int a){return absent(a);}',
  'pure int f(int a){return a;}pure int p(bool b,int a){return q(b,a);}pure int q(bool b,int a){if(b){return p(b,a);}else{return f(a);}}pure int main(bool b,int a){return q(b,a);}',
  'pure int f(int a){return a;}pure int p(int a){return f(a);}pure int q(bool b,int a){if(b){return p(b);}else{return f(a);}}pure int main(bool b,int a){return q(b,a);}',

  'pure int f(int a){return a;}pure bool pick(bool b,int a){if(b){return f(a);}else{return f(a);}}pure bool main(bool b,int a){return pick(b,a);}',
  'pure int f(int a){return a;}pure int pick(int b,int a){if(b){return f(a);}else{return f(a);}}pure int main(int b,int a){return pick(b,a);}',
  'pure int f(int a){return a;}pure int pick(bool b,int a){if(b){return f(a);}else{return f(b);}}pure int main(bool b,int a){return pick(b,a);}',
  'pure int f(int a){return a;}pure int pick(bool b,int a){if(b){return f(a);}else{return pick(b,a);}}pure int main(bool b,int a){return pick(b,a);}',

  'pure int leaf(int a){return a;}pure bool bad(int a){return leaf(a);}pure bool main(int a){return bad(a);}',
  'pure int leaf(int a){return a;}pure int wrong(bool a){return leaf(a);}pure int main(bool a){return wrong(a);}',
  'pure int leaf(int a){return a;}pure int one(int a){return leaf(a);}pure bool two(int a){return one(a);}pure bool main(int a){return two(a);}',
  'pure int a(int x){return b(x);}pure int b(int x){return a(x);}pure int main(int x){return a(x);}',

  'pure int f(int a){return a;}pure bool g(int a){return true;}pure int main(int a){return f(g(a));}',
  'pure int f(int a){return a;}pure int main(int a){return f(f());}',
  'pure int f(int a){return a;}pure int main(int a){return f(f(f(a)));}',
  'pure int f(int a){return a;}pure int main(int a){int b=f(f(a));int c=f(f(b));return f(c);}',
  'pure int f(int a){return a;}pure int main(int a){return f(f(a),a);}',
  'pure int f(int a){return a;}pure int main(int a){return f(main(a));}',

  'pure int up(int a){return a;}pure int main(int a){return up();}',
  'pure int up(int a){return a;}pure bool main(int a){return up(a);}',
  'pure int up(int a){return a;}pure int main(bool a){return up(a);}',
  'pure int up(int a){return up(a);}pure int main(int a){return up(a);}',
  'pure int up(int a){return a;}pure int main(int a){return main(a);}',
  'pure int up(int a){return a;}pure int up(int a){return a+1;}pure int main(int a){return up(a);}',
  'pure int up(int a){return a;}pure int main(int a){int b=up(c);return up(a);}',
  'pure int up(int a){return a;}pure int main(int a){return up(a);} pure int main(){return 0;}',
  ]
  for s in bad:
   src.write_text(s);got=check(emit);assert got.startswith('ERR '),(s,got);counts['rejected']+=1
  # Independent ordinary compiler produces the same result as the CIG4 VM.
  helpers=[helper_wire("pure int dec(int a){return a-1;}"),helper_wire(("pure int pass(int a){return dec(a);}",[1,1,1,0,1,0])),helper_wire(("pure int pick(bool b,int a){if(b){return pass(a);}else{return dec(a);}}",[2,2,1,1,0,1,1,1,0,1,1],"branch"))]
  stages=[(2,1,[0,1])]
  raw=b'CIG4'+bytes([2,2,1,1,3,1])+b''.join(bytes([t,k,len(sl),*sl]) for t,k,sl in stages)+b''.join(struct.pack('<H',len(h))+h for h in helpers)
  src.write_text("pure int dec(int a){return a-1;}pure int pass(int a){return dec(a);}pure int pick(bool b,int a){if(b){return pass(a);}else{return dec(a);}}pure int main(bool b,int a){return pick(b,a);}")
  assert check(emit)=='CIG4 '+raw.hex()
  pr.write_bytes(raw);args.write_bytes(b'CJA4'+args_wire((True,20))[4:]);fuel.write_bytes(b'CJF4'+struct.pack('<H',320))
  assert check(meter)==model(stages,helpers,(True,20),320)
  assert check(meter).split(' FUEL ')[0]=='RESULT I64 '+call(reference).decode().strip()
  counts['reference']+=1
 print(counts)
if __name__=='__main__':run(*sys.argv[1:])
