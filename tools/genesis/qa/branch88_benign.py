"""One lexical branch loan and ordinary selected continuation, own arithmetic."""
import argparse,ctypes,hashlib,itertools,json,subprocess,tempfile
from pathlib import Path
H=lambda b:hashlib.sha256(b).hexdigest()
M=-(1<<63); X=(1<<63)-1
def run(exe,*a):return subprocess.run([exe,'typed',*map(str,a)],capture_output=True,timeout=60)
def ok(exe,*a):
 p=run(exe,*a);assert p.returncode==0 and not p.stderr,(a,p.stderr);return p.stdout
p=argparse.ArgumentParser()
for n in ('candidate','dur','reference','llc','report'):p.add_argument('--'+n,type=Path,required=True)
a=p.parse_args();c,d,ref,llc=(a.candidate.resolve(),a.dur.resolve(),a.reference.resolve(),a.llc.resolve());count={}
def add(k):count[k]=count.get(k,0)+1
with tempfile.TemporaryDirectory()as td:
 w=Path(td);src=w/'sample.dur';ir=w/'sample.durir'
 source='int adjust(int n,int y,bool flag){mut int x=n;if(flag){mut ref int ptr=mut ref x;*ptr=*ptr*2;}else{mut ref int ptr=mut ref x;*ptr=*ptr-y;}return x-1;}bool negate(bool n,bool flag){mut bool x=n;if(flag){mut ref bool ptr=mut ref x;*ptr=!*ptr;}else{x=n;}return x;}int main(){return adjust(21,3,true);}'
 src.write_text(source);assert run(ref,'ir',src).returncode
 wire=ok(c,'ir',src);assert wire==ok(d,'ir',src);ir.write_bytes(wire);add('exact_wire')
 ll=w/'x.ll';obj=w/'x.o';so=w/'x.so';ll.write_bytes(ok(c,'llvm',src,'--target','x86_64-linux'))
 subprocess.run([llc,'-filetype=obj','-relocation-model=pic',ll,'-o',obj],check=True,capture_output=True,timeout=30)
 subprocess.run(['cc','-shared',obj,'-o',so],check=True,capture_output=True,timeout=30)
 lib=ctypes.CDLL(str(so));values=[M,M+1,M//2,-41,-1,0,1,20,41,X//2,X-1,X]
 fn=lib.dur8_adjust;fn.argtypes=[ctypes.c_int64,ctypes.c_int64,ctypes.c_uint8,ctypes.POINTER(ctypes.c_int64)];fn.restype=ctypes.c_int32
 for x,y,b in itertools.product(values,(-5,-1,0,1,5),(False,True)):
  intermediate=x*2 if b else x-y;want=intermediate-1;valid=all(M<=v<=X for v in (intermediate,want))
  for exe in (c,d):
   r=json.loads(ok(exe,'run',ir,'--function','adjust','--arg',x,'--arg',y,'--arg',str(b).lower()))
   if valid:assert r['outcome']=='returned' and r['value']=={'int':str(want)};add('vm_numeric')
   else:assert r['outcome']=='trapped' and r['trap']['kind']=='overflow';add('vm_overflow')
  out=ctypes.c_int64(-123);status=fn(x,y,b,ctypes.byref(out))
  if valid:assert status==0 and out.value==want;add('native_numeric')
  else:assert status==1 and out.value==-123;add('native_trap_no_store')
 fn=lib.dur8_negate;fn.argtypes=[ctypes.c_uint8,ctypes.c_uint8,ctypes.POINTER(ctypes.c_uint8)];fn.restype=ctypes.c_int32
 for n,b in itertools.product((False,True),repeat=2):
  want=n!=b;out=ctypes.c_uint8(255);assert fn(n,b,ctypes.byref(out))==0 and out.value==int(want);add('native_bool')
  for exe in (c,d):
   r=json.loads(ok(exe,'run',ir,'--function','negate','--arg',str(n).lower(),'--arg',str(b).lower()));assert r['outcome']=='returned' and r['value']=={'bool':want};add('vm_bool')
 for old in ['int main(){return 42;}','int main(){mut int x=20;if(true){mut ref int p=mut ref x;*p=*p+22;return *p;}else{return 0;}}']:
  src.write_text(old);assert ok(c,'ir',src)==ok(ref,'ir',src);add('prior_exact')
 for bad in ['int main(){mut int x=1;if(true){mut ref int p=mut ref x;*p=2;}else{x=3;}if(true){mut ref int q=mut ref x;*q=42;}else{x=0;}return x;}',
             'int main(){mut int x=1;if(true){mut ref int p=mut ref x;*p=2;}else{x=3;}return *p;}']:
  src.write_text(bad);before=src.read_bytes();assert run(c,'ir',src).returncode and src.read_bytes()==before;add('ordinary_unsupported')
a.report.write_text(json.dumps({'compiler':H(c.read_bytes()),'reference':H(ref.read_bytes()),'llc':H(llc.read_bytes()),'counts':count,'unexpected':0,'proof':False},indent=2)+'\n')
