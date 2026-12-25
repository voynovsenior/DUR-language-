#!/usr/bin/env python3
"""Native IR8 checked arithmetic pair, equivalent explicit C/Rust/Zig; not a language ranking."""
import argparse, hashlib, itertools, json, os, platform, random, re, shutil, statistics, subprocess, tempfile
from pathlib import Path
import bitwise_compare as b

MIN=-(1<<63);MAX=(1<<63)-1;MASK=(1<<64)-1;SENTINEL=0x13579BDF2468ACE0
KERNELS={
 'checked_mul_add_div3':{
  'dur':'int kernel(int a,int b,int c){int p=a*b;int q=p+c;return q/3;}',
  'c':'int64_t p,q;if(__builtin_mul_overflow(a,b,&p)||__builtin_add_overflow(p,c,&q))return 1;*out=q/3;return 0;',
  'rust':'let Some(p)=a.checked_mul(b) else {return 1;};let Some(q)=p.checked_add(c) else {return 1;};unsafe{out.write(q/3);}0',
  'zig':'const p=@mulWithOverflow(a,b);if(p[1]!=0)return 1;const q=@addWithOverflow(p[0],c);if(q[1]!=0)return 1;out.*=@divTrunc(q[0],3);return 0;'
 },
 'lazy_branch_div_sub':{
  'dur':'int kernel(int a,int b,int c){if(c<0){return a/b;}else{return a-b;}}',
  'c':'int64_t q;if(c<0){if(b==0||(a==INT64_MIN&&b==-1))return 1;q=a/b;}else{if(__builtin_sub_overflow(a,b,&q))return 1;}*out=q;return 0;',
  'rust':'let q=if c<0 {a.checked_div(b)} else {a.checked_sub(b)};let Some(q)=q else{return 1;};unsafe{out.write(q);}0',
  'zig':'if(c<0){if(b==0 or (a==(-9223372036854775808) and b==(-1)))return 1;out.*=@divTrunc(a,b);}else{const q=@subWithOverflow(a,b);if(q[1]!=0)return 1;out.*=q[0];}return 0;'
 }
}
DRIVER=r"""#define _POSIX_C_SOURCE 200809L
#include <inttypes.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
extern int32_t dur8_kernel(int64_t,int64_t,int64_t,int64_t*);
static uint64_t next(uint64_t *s){*s=*s*UINT64_C(6364136223846793005)+UINT64_C(1442695040888963407);return *s;}
static int64_t signed_bits(uint64_t v){int64_t x;memcpy(&x,&v,sizeof x);return x;}
static uint64_t timer(void){struct timespec t;if(clock_gettime(CLOCK_MONOTONIC,&t))exit(2);return (uint64_t)t.tv_sec*UINT64_C(1000000000)+(uint64_t)t.tv_nsec;}
static int32_t checked(int64_t a,int64_t b,int64_t c,int64_t *out){
 int32_t status=dur8_kernel(a,b,c,out);
 if(status!=0 && (status!=1 || *out!=INT64_C(0x13579BDF2468ACE0)))exit(3);
 return status;
}
int main(int argc,char **argv){
 if(argc!=2)return 2;
 if(!strcmp(argv[1],"--vectors")){
  int64_t a,b,c;while(scanf("%"SCNd64" %"SCNd64" %"SCNd64,&a,&b,&c)==3){
    int64_t out=INT64_C(0x13579BDF2468ACE0);
    int32_t status=checked(a,b,c,&out);printf("%"PRId32" %"PRId64"\n",status,out);
  }return 0;
 }
 uint64_t n=strtoull(argv[1],0,10),s=UINT64_C(11400714819323198485),sum=0,ok=0,traps=0,start=timer();
 for(uint64_t i=0;i<n;++i){
  uint64_t ra=next(&s),rb=next(&s),rc=next(&s);
  int64_t a,b,c;
  switch(i%8){
   case 0:a=signed_bits(ra);b=signed_bits(rb);c=signed_bits(rc);break;
   case 1:a=(int64_t)(ra%200001)-100000;b=(int64_t)(rb%200001)-100000;c=(int64_t)(rc%200001)-100000;break;
   case 2:a=signed_bits(ra);b=1;c=signed_bits(rc);break;
   case 3:a=signed_bits(ra);b=0;c=signed_bits(rc);break;
   case 4:a=INT64_MIN;b=-1;c=-1;break;
   case 5:a=INT64_MIN;b=1;c=0;break;
   case 6:a=INT64_MAX;b=-1;c=0;break;
   default:a=signed_bits(ra);b=-1;c=signed_bits(rc);break;
  }
  int64_t out=INT64_C(0x13579BDF2468ACE0);
  int32_t status=checked(a,b,c,&out);if(status==0)++ok;else ++traps;
  sum+=(uint64_t)out+(uint64_t)status*UINT64_C(0x9E3779B97F4A7C15);
 }
 printf("%"PRIu64" %"PRIu64" %"PRIu64" %"PRIu64"\n",sum,ok,traps,timer()-start);
 return 0;
}
"""
def digest(f):return hashlib.sha256(Path(f).read_bytes()).hexdigest()
def signed(v):return v if v<1<<63 else v-(1<<64)
def inputs(n):
 s=b.SEED
 for i in range(n):
  vals=[]
  for _ in range(3):s=(s*b.MULT+b.INC)&MASK;vals.append(s)
  a,c,d=vals
  if i%8==0:yield tuple(map(signed,vals))
  elif i%8==1:yield tuple(v%200001-100000 for v in vals)
  elif i%8==2:yield signed(a),1,signed(d)
  elif i%8==3:yield signed(a),0,signed(d)
  elif i%8==4:yield MIN,-1,-1
  elif i%8==5:yield MIN,1,0
  elif i%8==6:yield MAX,-1,0
  else:yield signed(a),-1,signed(d)
def div(a,b):return abs(a)//abs(b)*(-1 if (a<0)!=(b<0) else 1)
def oracle(k,args):
 a,c,d=args
 if k=='checked_mul_add_div3':
  p=a*c;q=p+d
  if not MIN<=p<=MAX or not MIN<=q<=MAX:return 1,SENTINEL
  return 0,div(q,3)
 if d<0:
  if c==0 or (a==MIN and c==-1):return 1,SENTINEL
  return 0,div(a,c)
 q=a-c
 return (0,q) if MIN<=q<=MAX else (1,SENTINEL)
def expected(k,n):
 total=ok=traps=0
 for args in inputs(n):
  status,out=oracle(k,args);ok+=status==0;traps+=status==1;total=(total+out+status*b.SEED)&MASK
 return total,ok,traps
def benchmark(a):
 if (platform.system(),platform.machine())!=('Linux','x86_64'):raise ValueError('native Linux x86_64 required')
 cc=Path(shutil.which(a.cc)).resolve();rustc=Path(shutil.which(a.rustc)).resolve()
 opt=a.llvm_bin/'opt';llc=a.llvm_bin/'llc'
 tools={'dur':a.dur,'cc':cc,'rustc':rustc,'llvm_opt':opt,'llvm_llc':llc}
 if a.zig:tools['zig']=Path(shutil.which(a.zig)).resolve()
 pins={k:digest(v)for k,v in tools.items()}
 if a.compiler_sha256:assert pins['dur']==a.compiler_sha256,'compiler pin mismatch'
 report=dict(scope='two checked i64 kernels; same C ABI, status/no-store contract, deterministic inputs and separate C driver; O2/ReleaseFast explicit checks, no LTO; latency includes RNG/driver overhead, not a language-wide ranking',host='Linux x86_64',kernel=platform.release(),cpu=next((x.split(':',1)[1].strip()for x in Path('/proc/cpuinfo').read_text().splitlines()if x.startswith('model name')),'unknown'),iterations_per_run=a.iterations,repeats=a.repeats,compiler_sha256=pins['dur'],tool_sha256=pins,tool_versions={k:b.version(v,'version'if k=='zig'else '--version')for k,v in tools.items()if k!='dur'},memory_metric='actual wait4 ru_maxrss direct subprocess and descendants as reported by kernel; maximum individual command, not combined pipeline peak',compilation_scope='DUR frontend + LLVM opt O2 + llc O2 vs C -O2 and Rust opt-level=2; Zig ReleaseFast with explicit overflow checks. Link separately via same cc. Generic x86_64 code generation; fresh Zig per-compile local cache, private shared global cache; warm-up omitted for all compilers.',affinity_cpu=a.affinity_cpu,available_cpu_count=len(os.sched_getaffinity(0)),kernels={})
 with tempfile.TemporaryDirectory(prefix='genesis-checked-pair-')as td:
  w=Path(td); helper=w/'measure';(w/'measure.c').write_text(b.MEASURE);subprocess.run([cc,'-std=c11','-O2',w/'measure.c','-o',helper],check=True,capture_output=True,timeout=30)
  (w/'driver.c').write_text(DRIVER);driver=w/'driver.o';b.timed([cc,'-std=c11','-O2','-c',w/'driver.c','-o',driver],w,helper)
  edges=[MIN,MIN+1,-63,-3,-1,0,1,3,63,MAX-1,MAX];vectors=list(itertools.product(edges,repeat=3))+list(inputs(257));vector_text=''.join(' '.join(map(str,row))+'\n'for row in vectors)
  for name,k in KERNELS.items():
   r=w/name;r.mkdir()
   bodies={
    'kernel.dur':k['dur']+'\nint main(){return 0;}\n',
    'kernel.c':'#include <stdint.h>\nint32_t dur8_kernel(int64_t a,int64_t b,int64_t c,int64_t*out){'+k['c']+'}\nint32_t dur8_main(int64_t*out){*out=0;return 0;}\n',
    'kernel.rs':'#![no_std]\n#[no_mangle] pub extern "C" fn dur8_kernel(a:i64,b:i64,c:i64,out:*mut i64)->i32{'+k['rust']+'}\n#[no_mangle] pub extern "C" fn dur8_main(out:*mut i64)->i32{unsafe{out.write(0);}0}\n',
    'kernel.zig':'export fn dur8_kernel(a:i64,b:i64,c:i64,out:*i64) callconv(.c) i32{'+k['zig']+'}\nexport fn dur8_main(out:*i64) callconv(.c) i32{out.*=0;return 0;}\n'}
   for f,s in bodies.items():(r/f).write_text(s)
   wants=expected(name,a.iterations);vector_expected=[oracle(name,row)for row in vectors]
   modes={
    'DUR IR8 + LLVM':lambda obj,ll,optll:[[a.dur,'typed','llvm',r/'kernel.dur','--target','x86_64-linux','--out',ll],[opt,'-passes=default<O2>,verify','-S',ll,'-o',optll],[llc,'-O2','-filetype=obj','-relocation-model=pic','-mtriple=x86_64-unknown-linux-gnu',optll,'-o',obj]],
    'C11 checked':lambda obj,ll,optll:[[cc,'-std=c11','-O2','-fPIC','-c',r/'kernel.c','-o',obj]],
    'Rust checked':lambda obj,ll,optll:[[rustc,'--edition=2021','--crate-name','kernel','--crate-type=lib','--emit=obj','-C','opt-level=2','-C','panic=abort','-C','relocation-model=pic',r/'kernel.rs','-o',obj]],
   }
   if 'zig'in tools:modes['Zig explicit checked']=lambda obj,ll,optll:[[tools['zig'],'build-obj','-O','ReleaseFast','-mcpu','baseline','-fPIC','--cache-dir',r/('zig-cache-'+obj.stem),'--global-cache-dir',w/'zig-global',r/'kernel.zig','-femit-bin='+str(obj)]]
   order=list(modes);out={lang:dict(compile_samples=[],link_samples=[],object_sizes=[],executable_sizes=[],runtime_ns=[],runtime_rss_bytes=[])for lang in order};exes={}
   for run in range(a.repeats+1):
    for lang in order[run%len(order):]+order[:run%len(order)]:
     tag=str(order.index(lang))+'_'+str(run);obj=r/(tag+'.o');ll=r/(tag+'.ll');optll=r/(tag+'.opt.ll');exe=r/(tag+'.exe')
     measurements=[b.timed(cmd,r,helper)for cmd in modes[lang](obj,ll,optll)]
     link=b.timed([cc,driver,obj,'-o',exe],r,helper)
     # Warm-up compilation omitted for every compiler; final executable is used consistently.
     if run:
      out[lang]['compile_samples'].append((sum(x[0]for x in measurements),max(x[1]for x in measurements)))
      out[lang]['link_samples'].append(link);out[lang]['object_sizes'].append(obj.stat().st_size);out[lang]['executable_sizes'].append(exe.stat().st_size)
     exes[lang]=exe
   for lang,exe in exes.items():
    probe=subprocess.run([exe,'--vectors'],input=vector_text,text=True,capture_output=True,timeout=30,check=True)
    got=[tuple(map(int,line.split()))for line in probe.stdout.splitlines()]
    assert not probe.stderr and got==vector_expected,(name,lang,'per-vector status/value mismatch')
   for run in range(a.repeats+1):
    for lang in order[run%len(order):]+order[:run%len(order)]:
     _,rss,raw=b.measured([exes[lang],str(a.iterations)],r,helper);m=re.fullmatch(r'(\d+) (\d+) (\d+) (\d+)\n',raw.decode('ascii'))
     if not m or tuple(map(int,m.groups()[:3]))!=wants:raise RuntimeError(f'{name}/{lang}: status, no-store or checksum mismatch')
     if run:out[lang]['runtime_ns'].append(int(m[4]));out[lang]['runtime_rss_bytes'].append(rss)
   for lang,v in out.items():
    v['compile']=b.metric(v.pop('compile_samples'));v['link']=b.metric(v.pop('link_samples'));v['median_runtime_ns_per_call']=round(statistics.median(v['runtime_ns'])/a.iterations,3);v['object_bytes']=v['object_sizes'][-1];v['executable_bytes']=v['executable_sizes'][-1]
   report['kernels'][name]=dict(source_sha256={f:hashlib.sha256(s.encode()).hexdigest()for f,s in bodies.items()},expected=dict(checksum=str(wants[0]),returned=wants[1],trapped=wants[2]),per_vector_status_value_no_store_checks_per_language=len(vectors),results=out)
 assert {k:digest(v)for k,v in tools.items()}==pins,'tool changed during benchmark'
 return report
if __name__=='__main__':
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--dur',type=Path,required=True);p.add_argument('--compiler-sha256');p.add_argument('--llvm-bin',type=Path,required=True);p.add_argument('--cc',default='cc');p.add_argument('--rustc',default='rustc');p.add_argument('--zig');p.add_argument('--iterations',type=int,default=1000000);p.add_argument('--repeats',type=int,default=5);p.add_argument('--report',type=Path,required=True);p.add_argument('--affinity-cpu',type=int)
 a=p.parse_args();a.dur=a.dur.resolve(strict=True);a.llvm_bin=a.llvm_bin.resolve(strict=True)
 if not 1<=a.iterations<=5000000 or not 1<=a.repeats<=10:p.error('iterations/repeats outside bounds')
 if a.affinity_cpu is not None:assert a.affinity_cpu in os.sched_getaffinity(0);os.sched_setaffinity(0,{a.affinity_cpu})
 a.report.write_text(json.dumps(benchmark(a),sort_keys=True,indent=2)+'\n')
