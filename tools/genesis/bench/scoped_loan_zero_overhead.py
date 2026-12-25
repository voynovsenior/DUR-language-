#!/usr/bin/env python3
"""Empirically compare generated IR/objects for four bounded scalar loan spellings.

This is exact artifact equality for selected source pairs, not a proof of
zero-cost abstractions for arbitrary DUR. Native execution is limited to the
explicitly verified host architecture in each run, never merely cross output.
"""
import argparse, ctypes, hashlib, itertools, json, platform, subprocess, tempfile
from pathlib import Path
MIN,MAX=-(1<<63),(1<<63)-1
PAIRS=[
 ("exclusive_scope","mut int x=a;{mut ref int p=mut ref x;*p=*p+b;}return x;","mut int x=a;{x=x+b;}return x;",False),
 ("shared_reborrow","mut int x=a;mut ref int p=mut ref x;{ref int q=ref p;int old=*q;*p=old+b;}return *p;","mut int x=a;{int old=x;x=old+b;}return x;",False),
 ("nested_owner","mut int x=a;{mut int y=b;mut ref int p=mut ref y;*p=*p+1;x=x+*p;}return x;","mut int x=a;{mut int y=b;y=y+1;x=x+y;}return x;",True),
 ("sequential_loans","mut int x=a;{mut ref int p=mut ref x;*p=*p+b;}{ref int p=ref x;return *p;}","mut int x=a;{x=x+b;}{return x;}",False),
]
TARGETS=("x86_64-linux","arm64-linux","arm64-macos")
def h(data):return hashlib.sha256(data).hexdigest()
def run(*a):
 p=subprocess.run([str(x) for x in a],capture_output=True,timeout=60)
 assert p.returncode==0,(a,p.returncode,p.stderr.decode(errors="replace"))
 return p.stdout
def oracle(a,b,plus):
 if plus:
  b+=1
  if not MIN<=b<=MAX:return None
 n=a+b
 return n if MIN<=n<=MAX else None
def module(body):return ("int f(int a,int b){"+body+"}int main(){return f(20,22);}\n").encode()
def main():
 p=argparse.ArgumentParser(description=__doc__);p.add_argument("--dur",type=Path,required=True);p.add_argument("--llc",type=Path,required=True);p.add_argument("--cc",default="cc");p.add_argument("--native-target",choices=("x86_64-linux","arm64-linux"),default="x86_64-linux");p.add_argument("--report",type=Path,required=True);u=p.parse_args()
 assert platform.system()=="Linux" and platform.machine()=={"x86_64-linux":"x86_64","arm64-linux":"aarch64"}[u.native_target],("native architecture mismatch",platform.machine(),u.native_target)
 dur,llc=u.dur.resolve(strict=True),u.llc.resolve(strict=True);rows=list(itertools.product((MIN,MIN+1,-42,-1,0,1,42,MAX-1,MAX),repeat=2))
 result={"compiler_sha256":h(dur.read_bytes()),"llc_sha256":h(llc.read_bytes()),"llc_version":run(llc,"--version").decode().splitlines()[0:2],"native_target":u.native_target,"scope":f"Four checked scalar loan/direct equivalent pairs; exact emitted LLVM/object equality; Linux native {u.native_target} only; other cross-target objects not executed; no general proof.", "pairs":[],"native_observations":0,"vm_observations":0}
 with tempfile.TemporaryDirectory(prefix="dur-loan-zero-overhead-") as tmp:
  for name,loan,direct,plus in PAIRS:
   d=Path(tmp)/name;d.mkdir();sources=[d/"loan.dur",d/"scalar.dur"]
   for f,body in zip(sources,(loan,direct)):f.write_bytes(module(body))
   row={"pair":name,"source_sha256":[h(f.read_bytes()) for f in sources],"targets":{}}
   for target in TARGETS:
    irs=[run(dur,"typed","llvm",f,"--target",target) for f in sources]
    assert irs[0]==irs[1],(name,target,"LLVM difference")
    objs=[]
    for i,ir in enumerate(irs):
     ll=d/f"{target}-{i}.ll";obj=d/f"{target}-{i}.o";ll.write_bytes(ir)
     run(llc,"-O2","-filetype=obj","-relocation-model=pic",ll,"-o",obj);objs.append(obj)
    assert objs[0].read_bytes()==objs[1].read_bytes(),(name,target,"object difference")
    row["targets"][target]={"llvm_sha256":h(irs[0]),"object_sha256":h(objs[0].read_bytes()),"object_bytes":objs[0].stat().st_size,"identical":True}
    if target==u.native_target:
     funcs=[]
     for i,obj in enumerate(objs):
      lib=d/f"native-{i}.so";run(u.cc,"-shared",obj,"-o",lib);f=ctypes.CDLL(str(lib)).dur8_f;f.argtypes=[ctypes.c_int64,ctypes.c_int64,ctypes.POINTER(ctypes.c_int64)];f.restype=ctypes.c_int32;funcs.append(f)
     for a,b in rows:
      want=oracle(a,b,plus);canary=0x1234ABCD7654321
      for f in funcs:
       out=ctypes.c_int64(canary);status=f(a,b,ctypes.byref(out))
       assert (status,out.value)==((1,canary) if want is None else (0,want)),(name,a,b,want,status,out.value)
       result["native_observations"]+=1
      for src in sources:
       report=json.loads(run(dur,"typed","run",src,"--function","f","--arg",a,"--arg",b))
       if want is None:assert report["trap"]["kind"]=="overflow",(name,a,b,report)
       else:assert int(report["value"]["int"])==want,(name,a,b,report)
       result["vm_observations"]+=1
   result["pairs"].append(row)
 assert h(dur.read_bytes())==result["compiler_sha256"]
 u.report.write_text(json.dumps(result,indent=2,sort_keys=True)+"\n")
 print("PASS",len(result["pairs"]),"pairs;",len(TARGETS)*len(PAIRS),"identical LLVM/object target comparisons;",result["native_observations"],"native and",result["vm_observations"],"VM observations")
if __name__=="__main__":main()
