#!/usr/bin/env python3
"""Native checked-i64 kernel: small benchmark, not a language-wide ranking."""
import argparse
import hashlib
import json
from pathlib import Path
import platform
import re
import shutil
import statistics
import subprocess
import tempfile

import bitwise_compare as b

MIN = -(1 << 63)
MAX = (1 << 63) - 1
MASK = (1 << 64) - 1
SENTINEL = 0x13579BDF2468ACE0
DUR = """int mix(int a,int b,int c){int p=a*b;int q=p+c;return q/3;}
int main(){return mix(7,6,0);}
"""
CPP = """#include <cstdint>
extern "C" std::int32_t dur8_mix(std::int64_t a,std::int64_t b,std::int64_t c,std::int64_t* out){
    std::int64_t p,q;
    if(__builtin_mul_overflow(a,b,&p)||__builtin_add_overflow(p,c,&q)) return 1;
    *out=q/3; return 0;
}
"""
RUST = """#![no_std]
#[no_mangle]
pub extern "C" fn dur8_mix(a:i64,b:i64,c:i64,out:*mut i64)->i32 {
    let Some(p)=a.checked_mul(b) else {return 1;};
    let Some(q)=p.checked_add(c) else {return 1;};
    unsafe{out.write(q/3);} 0
}
"""
DRIVER = r"""#define _POSIX_C_SOURCE 200809L
#include <inttypes.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
extern int32_t dur8_mix(int64_t,int64_t,int64_t,int64_t*);
static uint64_t next(uint64_t *s) { *s=*s*UINT64_C(6364136223846793005)+UINT64_C(1442695040888963407); return *s; }
static int64_t signed_bits(uint64_t v) { int64_t x; memcpy(&x,&v,sizeof x);return x; }
static uint64_t timer(void) { struct timespec t; if(clock_gettime(CLOCK_MONOTONIC,&t)) exit(2); return (uint64_t)t.tv_sec*UINT64_C(1000000000)+(uint64_t)t.tv_nsec; }
int main(int argc,char**argv){
    if(argc!=2)return 2;
    uint64_t n=strtoull(argv[1],0,10),s=UINT64_C(11400714819323198485),sum=0,ok=0,traps=0,start=timer();
    for(uint64_t i=0;i<n;++i){
        uint64_t ra=next(&s),rb=next(&s),rc=next(&s);
        int64_t a,b,c;
        if(i%4==0){a=signed_bits(ra);b=signed_bits(rb);c=signed_bits(rc);}
        else if(i%4==1){a=(int64_t)(ra%200001)-100000;b=(int64_t)(rb%200001)-100000;c=(int64_t)(rc%200001)-100000;}
        else if(i%4==2){a=signed_bits(ra);b=1;c=signed_bits(rc);}
        else {a=signed_bits(ra);b=0;c=signed_bits(rc);}
        int64_t out=INT64_C(0x13579BDF2468ACE0);
        int32_t status=dur8_mix(a,b,c,&out);
        if(status==0)++ok;
        else if(status==1 && out==INT64_C(0x13579BDF2468ACE0))++traps;
        else return 3;
        sum+=(uint64_t)out + (uint64_t)status*UINT64_C(0x9E3779B97F4A7C15);
    }
    printf("%" PRIu64 " %" PRIu64 " %" PRIu64 " %" PRIu64 "\n",sum,ok,traps,timer()-start);
    return 0;
}
"""

def signed(v):
    return v if v < (1<<63) else v-(1<<64)

def oracle(n):
    s=b.SEED; total=ok=traps=0
    for i in range(n):
        s=(s*b.MULT+b.INC)&MASK; ra=s
        s=(s*b.MULT+b.INC)&MASK; rb=s
        s=(s*b.MULT+b.INC)&MASK; rc=s
        if i%4==0:a,c,d=signed(ra),signed(rb),signed(rc)
        elif i%4==1:a,c,d=(ra%200001)-100000,(rb%200001)-100000,(rc%200001)-100000
        elif i%4==2:a,c,d=signed(ra),1,signed(rc)
        else:a,c,d=signed(ra),0,signed(rc)
        p=a*c; q=p+d
        if MIN<=p<=MAX and MIN<=q<=MAX:
            value=abs(q)//3*(-1 if q<0 else 1);ok+=1;status=0
        else:value=SENTINEL;traps+=1;status=1
        total=(total+value+status*b.SEED)&MASK
    return total,ok,traps

def benchmark(args):
    system,machine=platform.system(),platform.machine().lower()
    target={('Linux','x86_64'):'x86_64-linux',('Linux','aarch64'):'arm64-linux',('Darwin','arm64'):'arm64-macos'}.get((system,machine))
    if target is None:raise ValueError('Native POSIX host required')
    cc,cpp,rustc=(shutil.which(x) for x in (args.cc,args.cpp,args.rustc))
    if not all((cc,cpp,rustc)):raise ValueError('Missing compiler')
    opt,args_llc=args.llvm_bin/'opt',args.llvm_bin/'llc'
    if not all(p.is_file() for p in (opt,args_llc)):raise ValueError('LLVM missing')
    expected=oracle(args.iterations)
    with tempfile.TemporaryDirectory(prefix='genesis-checked-bench-') as td:
        w=Path(td)
        for f,s in [('mix.dur',DUR),('mix.cpp',CPP),('mix.rs',RUST),('driver.c',DRIVER),('measure.c',b.MEASURE)]:
            (w/f).write_text(s,encoding='ascii')
        helper=w/'measure'
        subprocess.run([cc,'-std=c11','-O2',w/'measure.c','-o',helper],check=True,capture_output=True,timeout=30)
        driver=w/'driver.o';b.timed([cc,'-std=c11','-O2','-c',w/'driver.c','-o',driver],w,helper)
        modes={
            'DUR Genesis typed LLVM':lambda obj,ll:[[args.dur,'typed','llvm',w/'mix.dur','--target',target,'--out',ll],[opt,'-passes=verify','-disable-output',ll],[args_llc,'-O2','-filetype=obj','-relocation-model=pic',ll,'-o',obj]],
            'C++ explicit checked arithmetic':lambda obj,ll:[[cpp,'-std=c++17','-O2','-fPIC','-c',w/'mix.cpp','-o',obj]],
            'Rust checked arithmetic':lambda obj,ll:[[rustc,'--edition=2021','--crate-name','mix','--crate-type=lib','--emit=obj','-C','opt-level=2','-C','panic=abort','-C','relocation-model=pic',w/'mix.rs','-o',obj]]
        }
        results={}
        for idx,(lang,commands) in enumerate(modes.items()):
            comp=[];links=[]
            for rep in range(args.repeats):
                obj=w/f'obj{idx}_{rep}.o';ll=w/f'ir{idx}_{rep}.ll';exe=w/f'exe{idx}_{rep}'
                samples=[b.timed(cmd,w,helper) for cmd in commands(obj,ll)]
                comp.append((sum(x[0] for x in samples),max(x[1] for x in samples)))
                links.append(b.timed([cc,driver,obj,'-o',exe],w,helper))
            record={'compile':b.metric(comp),'link':b.metric(links),'object_bytes':obj.stat().st_size,'executable_bytes':exe.stat().st_size,'runtime_ns_per_call':[],'runtime_rss_bytes':[]}
            for rep in range(args.repeats+1):
                _,rss,raw=b.measured([exe,str(args.iterations)],w,helper)
                m=re.fullmatch(r'(\d+) (\d+) (\d+) (\d+)\n',raw.decode('ascii'))
                if not m or tuple(map(int,m.groups()[:3]))!=expected:raise RuntimeError(f'{lang} differs from independent oracle (checksum/status/no-store)')
                if rep:
                    record['runtime_ns_per_call'].append(round(int(m[4])/args.iterations,3))
                    record['runtime_rss_bytes'].append(rss)
            record['median_runtime_ns_per_call']=round(statistics.median(record['runtime_ns_per_call']),3)
            results[lang]=record
        return {'scope':'one checked signed i64 kernel, same native C caller, separate objects, O2, no LTO, includes caller/RNG/status/branch overhead; not general language rankings',
                'platform':f'{system} {machine}','compiler_sha256':hashlib.sha256(args.dur.read_bytes()).hexdigest(),
                'tool_versions':{'cc':b.version(cc),'cpp':b.version(cpp),'rustc':b.version(rustc),'llvm':b.version(args_llc)},
                'iterations':args.iterations,'repeats':args.repeats,'expected':{'checksum':expected[0],'returned':expected[1],'trapped':expected[2]},'results':results}
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--dur',type=Path,required=True);p.add_argument('--llvm-bin',type=Path,required=True)
    p.add_argument('--cc',default='cc');p.add_argument('--cpp',default='c++');p.add_argument('--rustc',default='rustc');p.add_argument('--iterations',type=int,default=1000000);p.add_argument('--repeats',type=int,default=5);p.add_argument('--report',type=Path)
    a=p.parse_args();a.dur=a.dur.resolve(strict=True);a.llvm_bin=a.llvm_bin.resolve(strict=True)
    if not 1<=a.iterations<=5000000 or not 1<=a.repeats<=10:p.error('iterations1..5000000; repeats1..10')
    data=json.dumps(benchmark(a),sort_keys=True,indent=2)+'\n'
    if a.report:
        with a.report.open('x') as out:out.write(data)
    print(data,end='')
