"""Finite benign multi-trait dispatch observations on own compiler source."""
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
 header='trait Twice{pure static int calc(Self x);}trait Switch{pure static int calc(Self x,int y);}impl Twice for int{static int calc(int x){return x*2;}}impl Switch for bool{static int calc(bool x,int y){if(x){return Twice::int::calc(y);}else{return Twice::int::calc(y)+1;}}}'
 source=header+'int main(){return Switch::bool::calc(true,21);}'
 src.write_text(source);assert run(ref,'ir',src).returncode
 wire=ok(c,'ir',src);assert wire==ok(d,'ir',src);ir.write_bytes(wire);add('exact_wire')
 ll=w/'x.ll';obj=w/'x.o';so=w/'x.so';ll.write_bytes(ok(c,'llvm',src,'--target','x86_64-linux'))
 subprocess.run([llc,'-filetype=obj','-relocation-model=pic',ll,'-o',obj],check=True,capture_output=True,timeout=30)
 subprocess.run(['cc','-shared',obj,'-o',so],check=True,capture_output=True,timeout=30)
 lib=ctypes.CDLL(str(so));native=lib.dur8___genesis_trait_Switch_bool_calc;native.argtypes=[ctypes.c_uint8,ctypes.c_int64,ctypes.POINTER(ctypes.c_int64)];native.restype=ctypes.c_int32
 values=[M,M+1,M//2-1,M//2,-41,-1,0,1,21,41,X//2,X//2+1,X-1,X]+list(range(-10,11))
 for flag,v in itertools.product((False,True),values):
  want=2*v+(0 if flag else 1);valid=M<=2*v<=X and M<=want<=X
  for exe in (c,d):
   r=json.loads(ok(exe,'run',ir,'--function','__genesis_trait_Switch_bool_calc','--arg',str(flag).lower(),'--arg',v))
   if valid:assert r['outcome']=='returned' and r['value']=={'int':str(want)};add('vm_numeric')
   else:assert r['outcome']=='trapped' and r['trap']['kind']=='overflow';add('vm_overflow')
  out=ctypes.c_int64(-123);status=native(int(flag),v,ctypes.byref(out))
  if valid:assert status==0 and out.value==want;add('native_numeric')
  else:assert status==1 and out.value==-123;add('native_trap_no_store')
 for old in ['int main(){return 42;}','trait A{pure static int f(Self x);}impl A for int{static int f(int x){return x;}}int main(){return A::int::f(42);}']:
  src.write_text(old);assert ok(c,'ir',src)==ok(ref,'ir',src);add('prior_exact')
 for bad in [header+'int main(){return Switch::bool::calc(2,21);}',header+'int main(){return Twice::int::calc(21);}']:
  src.write_text(bad);before=src.read_bytes();assert run(c,'ir',src).returncode and src.read_bytes()==before;add('ordinary_unsupported')
a.report.write_text(json.dumps({'compiler':H(c.read_bytes()),'reference':H(ref.read_bytes()),'llc':H(llc.read_bytes()),'counts':count,'unexpected':0,'proof':False},indent=2)+'\n')
