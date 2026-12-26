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
 header='trait Steps{pure static int calc(Self x);pure static int step(Self x){return Steps::Self::calc(x)+2;}}impl Steps for int{static int calc(int x){return x*2;}}'
 source=header+'int main(){return Steps::int::step(20);}'
 src.write_text(source);assert run(ref,'ir',src).returncode
 wire=ok(c,'ir',src);assert wire==ok(d,'ir',src);ir.write_bytes(wire);add('exact_wire')
 ll=w/'x.ll';obj=w/'x.o';so=w/'x.so';ll.write_bytes(ok(c,'llvm',src,'--target','x86_64-linux'))
 subprocess.run([llc,'-filetype=obj','-relocation-model=pic',ll,'-o',obj],check=True,capture_output=True,timeout=30)
 subprocess.run(['cc','-shared',obj,'-o',so],check=True,capture_output=True,timeout=30)
 lib=ctypes.CDLL(str(so));native=lib.dur8___genesis_trait_Steps_i64_step;native.argtypes=[ctypes.c_int64,ctypes.POINTER(ctypes.c_int64)];native.restype=ctypes.c_int32
 values=[M,M+1,M//2-1,M//2,-41,-1,0,1,20,41,X//2,X//2+1,X-1,X]+list(range(-10,11))
 for v in values:
  want=2*v+2;valid=M<=2*v<=X and M<=want<=X
  for exe in (c,d):
   r=json.loads(ok(exe,'run',ir,'--function','__genesis_trait_Steps_i64_step','--arg',v))
   if valid:assert r['outcome']=='returned' and r['value']=={'int':str(want)};add('vm_numeric')
   else:assert r['outcome']=='trapped' and r['trap']['kind']=='overflow';add('vm_overflow')
  out=ctypes.c_int64(-123);status=native(v,ctypes.byref(out))
  if valid:assert status==0 and out.value==want;add('native_numeric')
  else:assert status==1 and out.value==-123;add('native_trap_no_store')
 src.write_text('trait Default{pure static Self calc(Self x){return x;}}impl Default for int{}impl Default for bool{static bool calc(bool x){return !x;}}int main(){if(Default::bool::calc(false)){return Default::int::calc(42);}else{return 0;}}')
 assert json.loads(ok(c,'run',src))['value']=={'int':'42'};add('override_and_default')
 for old in ['int main(){return 42;}','trait A{pure static int f(Self x);}impl A for int{static int f(int x){return x;}}int main(){return A::int::f(42);}']:
  src.write_text(old);assert ok(c,'ir',src)==ok(ref,'ir',src);add('prior_exact')
 for bad in [header+'int main(){return Steps::int::step(true);}','trait A{pure static int f(Self x){return A::Self::f(x);}}impl A for int{}int main(){return A::int::f(42);}']:
  src.write_text(bad);before=src.read_bytes();assert run(c,'ir',src).returncode and src.read_bytes()==before;add('ordinary_unsupported')
a.report.write_text(json.dumps({'compiler':H(c.read_bytes()),'reference':H(ref.read_bytes()),'llc':H(llc.read_bytes()),'counts':count,'unexpected':0,'proof':False},indent=2)+'\n')
