"""Independent CIG0 wire construction and metered CIB5 oracle."""
import itertools,os,struct,subprocess,sys,tempfile
from pathlib import Path
from typed_entry_oracle import oracle,encode,args_wire
from typed_graph_meter_oracle import model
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
 counts=dict(prior=0,results=0,overflow=0,fuel=0,canonical=0,rejected=0,scope=0,reference=0)
 def helper_wire(text):
  sig=text.split('(',1)[1].split(')',1)[0].split(',')
  n=text.split('(',1)[0].split()[-1]
  source=text.replace(n+'(','main(',1).encode()
  return encode(oracle(source,tuple(False if x.startswith('bool ') else 0 for x in sig if x)))
 for p in (emit,meter):assert call(p)==b'-1\n';counts['scope']+=1
 with tempfile.TemporaryDirectory() as td:
  env["DUR_STORAGE_ROOT"]=td;d=Path(td)
  src,pr,args,fuel=[d/x for x in ("source.dur","program.cig0","args.cja0","fuel.cjf0")]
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
   raw=b'CIG0'+bytes([len(kinds),*kinds,stages[-1][1],len(helpers),len(stages)])+b''.join(bytes([t,k,len(sl),*sl]) for t,k,sl in stages)+b''.join(struct.pack('<H',len(h))+h for h in helpers)
   for whole in ('\n'.join(sources+[main]),main+'\n'+'\n'.join(sources)):
    src.write_text(whole);got=check(emit);assert got=='CIG0 '+raw.hex(),(whole,got,raw.hex());counts['canonical']+=1
    if index<11:
     assert check(old_emit)=='CIBF '+(b'CIBF'+raw[4:]).hex();counts['prior']+=1
   pr.write_bytes(raw)
   for values in itertools.product(*(vs if k==1 else (False,True) for k in kinds)):
    args.write_bytes(b'CJA0'+args_wire(values)[4:])
    full=model(stages,helpers,values,320);spent=int(full.rsplit(' ',1)[1])
    for budget in set(range(spent+2))|{320}:
     fuel.write_bytes(b'CJF0'+struct.pack('<H',budget))
     want=model(stages,helpers,values,budget)
     got=check(meter);assert got==want,(values,budget,got,want)
     counts['fuel' if 'exhausted' in want else 'overflow' if 'overflow' in want else 'results']+=1
  bad=[
  'pure int main(int a){return absent(a);}',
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
  # Independent ordinary compiler produces the same result as the CIG0 VM.
  helpers=[helper_wire("pure int inc(int a){return a+1;}"),helper_wire("pure int twice(int a){return a*2;}")]
  stages=[(0,1,[0]),(1,1,[1]),(0,1,[2])]
  raw=b'CIG0'+bytes([1,1,1,2,3])+b''.join(bytes([t,k,len(sl),*sl]) for t,k,sl in stages)+b''.join(struct.pack('<H',len(h))+h for h in helpers)
  src.write_text("pure int inc(int a){return a+1;}pure int twice(int a){return a*2;}pure int main(int a){int b=twice(inc(a));return inc(b);}")
  assert check(emit)=='CIG0 '+raw.hex()
  pr.write_bytes(raw);args.write_bytes(b'CJA0'+args_wire((8,))[4:]);fuel.write_bytes(b'CJF0'+struct.pack('<H',320))
  assert check(meter)==model(stages,helpers,(8,),320)
  assert check(meter).split(' FUEL ')[0]=='RESULT I64 '+call(reference).decode().strip()
  counts['reference']+=1
 print(counts)
if __name__=='__main__':run(*sys.argv[1:])
