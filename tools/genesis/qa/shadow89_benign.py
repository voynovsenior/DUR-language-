"""Own lexical shadow identities and original initializer resolution, finite checked VM/native."""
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
 source='int adjust(int n,int y){mut int x=n;mut ref int p=mut ref x;{mut int x=y;mut ref int p=mut ref x;*p=*p-2;}*p=*p+3;return x;}int init(int n){int x=n;{int x=x-1;ref int p=ref x;return *p;}}int owner(int n,int y){int x=n;ref int p=ref x;{int x=y;ref int q=ref x;return *q-*p;}}bool flag(bool n,bool y){mut bool q=n;mut ref bool p=mut ref q;{mut bool q=y;mut ref bool p=mut ref q;*p=!*p;}*p=!*p;return q;}int main(){return adjust(39,7);}'
 src.write_text(source);assert run(ref,'ir',src).returncode
 wire=ok(c,'ir',src);assert wire==ok(d,'ir',src);ir.write_bytes(wire);add('exact_wire')
 ll=w/'x.ll';obj=w/'x.o';so=w/'x.so';ll.write_bytes(ok(c,'llvm',src,'--target','x86_64-linux'))
 subprocess.run([llc,'-filetype=obj','-relocation-model=pic',ll,'-o',obj],check=True,capture_output=True,timeout=30)
 subprocess.run(['cc','-shared',obj,'-o',so],check=True,capture_output=True,timeout=30)
 lib=ctypes.CDLL(str(so));values=[M,M+1,M//2,-41,-1,0,1,20,41,X//2,X-1,X]
 for name,rows in [('adjust',list(itertools.product(values,(-5,-1,0,1,5,M,X)))),('owner',list(itertools.product(values,(-5,-1,0,1,5,M,X)))),('init',[(x,)for x in values])]:
  fn=getattr(lib,'dur8_'+name);fn.argtypes=[ctypes.c_int64]*(1 if name=='init'else 2)+[ctypes.POINTER(ctypes.c_int64)];fn.restype=ctypes.c_int32
  for av in rows:
   x=av[0];y=av[1]if len(av)>1 else None
   seq=(y-2,x+3)if name=='adjust'else(y-x,)if name=='owner'else(x-1,)
   want=seq[-1];valid=all(M<=v<=X for v in seq)
   for exe in (c,d):
    args=sum((['--arg',z]for z in av),[]);r=json.loads(ok(exe,'run',ir,'--function',name,*args))
    if valid:assert r['outcome']=='returned' and r['value']=={'int':str(want)};add('vm_numeric')
    else:assert r['outcome']=='trapped' and r['trap']['kind']=='overflow';add('vm_overflow')
   out=ctypes.c_int64(-123);status=fn(*av,ctypes.byref(out))
   if valid:assert status==0 and out.value==want;add('native_numeric')
   else:assert status==1 and out.value==-123;add('native_trap_no_store')
 fn=lib.dur8_flag;fn.argtypes=[ctypes.c_uint8,ctypes.c_uint8,ctypes.POINTER(ctypes.c_uint8)];fn.restype=ctypes.c_int32
 for n,y in itertools.product((False,True),repeat=2):
  want=not n;out=ctypes.c_uint8(255);assert fn(n,y,ctypes.byref(out))==0 and out.value==int(want);add('native_bool')
  for exe in (c,d):
   r=json.loads(ok(exe,'run',ir,'--function','flag','--arg',str(n).lower(),'--arg',str(y).lower()));assert r['outcome']=='returned' and r['value']=={'bool':want};add('vm_bool')
 for old in ['int main(){return 42;}','int main(){mut int x=20;{mut ref int p=mut ref x;*p=*p+22;}return x;}']:
  src.write_text(old);assert ok(c,'ir',src)==ok(ref,'ir',src);add('prior_exact')
 for bad in ['int main(){int x=1;{int x=2;ref int p=ref x;}return *p;}','int main(){int x=1;{int x=2;int x=3;ref int p=ref x;return *p;}}']:
  src.write_text(bad);before=src.read_bytes();assert run(c,'ir',src).returncode and src.read_bytes()==before;add('ordinary_unsupported')
a.report.write_text(json.dumps({'compiler':H(c.read_bytes()),'reference':H(ref.read_bytes()),'llc':H(llc.read_bytes()),'counts':count,'unexpected':0,'proof':False},indent=2)+'\n')
