"""Finite benign static defaults on own pure scalar source, actual VM and LLVM x64."""
import argparse,ctypes,hashlib,itertools,json,subprocess,tempfile
from pathlib import Path
H=lambda b:hashlib.sha256(b).hexdigest()
M=-(1<<63);X=(1<<63)-1
def run(exe,*a):return subprocess.run([exe,'typed',*map(str,a)],capture_output=True,timeout=60)
def ok(exe,*a):
 p=run(exe,*a);assert p.returncode==0 and not p.stderr,(a,p.stderr);return p.stdout
p=argparse.ArgumentParser()
for n in ('candidate','dur','reference','llc','report'):p.add_argument('--'+n,type=Path,required=True)
a=p.parse_args();c,d,ref,llc=(a.candidate.resolve(),a.dur.resolve(),a.reference.resolve(),a.llc.resolve());count={}
def add(k):count[k]=count.get(k,0)+1
with tempfile.TemporaryDirectory()as td:
 w=Path(td);src=w/'sample.dur';ir=w/'sample.durir'
 header='trait A{pure static int calc(Self x,int y);}trait B{pure static int calc(Self x,int y);}impl A for int{static int calc(int x,int y){return x+y;}}impl A for bool{static int calc(bool x,int y){if(x){return y+2;}else{return y;}}}impl B for int{static int calc(int x,int y){return x-y;}}impl B for bool{static int calc(bool x,int y){if(x){return y;}else{return y-2;}}}'
 source=header+'int both<T:A+B>(T a,int y){return A::auto::calc(a,y)+B::auto::calc(a,y);}int main(){return both::<int>(21,0)+both::<bool>(true,-1);}'
 src.write_text(source);assert run(ref,'ir',src).returncode
 wire=ok(c,'ir',src);assert wire==ok(d,'ir',src);ir.write_bytes(wire);add('exact_wire')
 ll=w/'x.ll';obj=w/'x.o';so=w/'x.so';ll.write_bytes(ok(c,'llvm',src,'--target','x86_64-linux'))
 subprocess.run([llc,'-filetype=obj','-relocation-model=pic',ll,'-o',obj],check=True,capture_output=True,timeout=30)
 subprocess.run(['cc','-shared',obj,'-o',so],check=True,capture_output=True,timeout=30)
 lib=ctypes.CDLL(str(so));values=[M,M+1,M//2,-41,-1,0,1,20,41,X//2,X-1,X]+list(range(-5,6))
 for t,pairs in [('i64',itertools.product(values,(-5,-1,0,1,5))),('bool',itertools.product((False,True),values))]:
  fn='both__genesis_'+t;native=getattr(lib,'dur8_'+fn);native.argtypes=[ctypes.c_uint8 if t=='bool' else ctypes.c_int64,ctypes.c_int64,ctypes.POINTER(ctypes.c_int64)];native.restype=ctypes.c_int32
  for x,y in pairs:
   left,right=(x+y,x-y)if t=='i64'else(y+2*int(x),y-2*int(not x));want=left+right;valid=all(M<=v<=X for v in (left,right,want))
   for exe in (c,d):
    r=json.loads(ok(exe,'run',ir,'--function',fn,'--arg',str(x).lower(),'--arg',y))
    if valid:assert r['outcome']=='returned' and r['value']=={'int':str(want)};add('vm_numeric')
    else:assert r['outcome']=='trapped' and r['trap']['kind']=='overflow';add('vm_overflow')
   out=ctypes.c_int64(-123);status=native(x,y,ctypes.byref(out))
   if valid:assert status==0 and out.value==want;add('native_numeric')
   else:assert status==1 and out.value==-123;add('native_trap_no_store')
 src.write_text('trait A{pure static Self f(Self x){return x;}}trait B{pure static int f(Self x);}impl A for int{}impl B for bool{static int f(bool x){if(x){return 42;}else{return 0;}}}int both<T:A,U:B>(T x,U y){T tmp=A::auto::f(x);return B::auto::f(y);}int main(){return both::<int,bool>(0,true);}')
 assert json.loads(ok(c,'run',src))['value']=={'int':'42'};add('override_and_default')
 for old in ['int main(){return 42;}','trait A{pure static int f(Self x);}impl A for int{static int f(int x){return x;}}int main(){return A::int::f(42);}']:
  src.write_text(old);assert ok(c,'ir',src)==ok(ref,'ir',src);add('prior_exact')
 for bad in ['trait A{pure static int f(Self x);}impl A for int{static int f(int x){return x;}}int f<T>(T a){return A::auto::f(a);}int main(){return f::<int>(42);}','trait A{pure static int f(Self x);}impl A for int{static int f(int x){return x;}}int f<T:A>(T a){return A::auto::f(a);}int main(){return f::<bool>(true);}']:
  src.write_text(bad);before=src.read_bytes();assert run(c,'ir',src).returncode and src.read_bytes()==before;add('ordinary_unsupported')
a.report.write_text(json.dumps({'compiler':H(c.read_bytes()),'reference':H(ref.read_bytes()),'llc':H(llc.read_bytes()),'counts':count,'unexpected':0,'proof':False},indent=2)+'\n')
