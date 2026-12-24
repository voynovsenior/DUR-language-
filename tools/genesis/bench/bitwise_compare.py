#!/usr/bin/env python3
"""Reproducible single native bitwise-function benchmark; not a language-wide ranking."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import statistics
import subprocess
import tempfile

MASK=(1<<64)-1
SEED=0x9E3779B97F4A7C15
MULT=6364136223846793005
INC=1442695040888963407

DUR='int blend(int a,int b,int c){return (a & b) ^ (~a & c);}\nint main(){return blend(1,2,3);}\n'
CPP='''#include <cstdint>
extern "C" std::int32_t dur3_blend(std::int64_t a,std::int64_t b,std::int64_t c,std::int64_t* out){*out=(a&b)^(~a&c);return 0;}
'''
RUST='''#![no_std]
#[no_mangle]
pub extern "C" fn dur3_blend(a:i64,b:i64,c:i64,out:*mut i64)->i32 {unsafe{out.write((a&b)^(!a&c));} 0}
'''
ZIG='''export fn dur3_blend(a:i64,b:i64,c:i64,out:*i64) callconv(.c) i32 { out.*=(a & b) ^ (~a & c); return 0; }
'''
DRIVER=r'''#define _POSIX_C_SOURCE 200809L
#include <inttypes.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
extern int32_t dur3_blend(int64_t,int64_t,int64_t,int64_t*);
static uint64_t next(uint64_t *s) { *s=*s*UINT64_C(6364136223846793005)+UINT64_C(1442695040888963407); return *s; }
static int64_t signed_bits(uint64_t v) { int64_t x; memcpy(&x,&v,sizeof x);return x; }
static uint64_t timer(void) { struct timespec t; if(clock_gettime(CLOCK_MONOTONIC,&t)) exit(2); return (uint64_t)t.tv_sec*UINT64_C(1000000000)+(uint64_t)t.tv_nsec; }
int main(int argc,char**argv){ if(argc!=2)return 2; uint64_t n=strtoull(argv[1],0,10),s=UINT64_C(11400714819323198485),sum=0; uint64_t start=timer();
for(uint64_t i=0;i<n;++i){int64_t a=signed_bits(next(&s));int64_t b=signed_bits(next(&s));int64_t c=signed_bits(next(&s));int64_t out=0;
if(dur3_blend(a,b,c,&out)!=0)return 3;sum=sum+(uint64_t)out;}
uint64_t elapsed=timer()-start; printf("%" PRIu64 " %" PRIu64 "\n",sum,elapsed);return 0;}
'''
# Narrow native measurement helper avoids inheriting the Python process's high
# water RSS mark across fork. wait4 measures the direct child and its reaped
# descendants as reported by the host kernel; code and flags are trusted.
MEASURE=r'''#define _DEFAULT_SOURCE
#define _POSIX_C_SOURCE 200809L
#include <inttypes.h>
#include <stdint.h>
#include <stdio.h>
#include <sys/resource.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>
static uint64_t ns(void){struct timespec t;if(clock_gettime(CLOCK_MONOTONIC,&t))_exit(125);return (uint64_t)t.tv_sec*UINT64_C(1000000000)+(uint64_t)t.tv_nsec;}
int main(int argc,char**argv){if(argc<2)return 125;struct rusage r;int status;uint64_t start=ns();pid_t p=fork();if(p==0){execvp(argv[1],argv+1);_exit(127);}if(p<0||wait4(p,&status,0,&r)!=p)return 125;
fprintf(stderr,"DUR_BENCH_MEASURE %" PRIu64 " %ld\n",ns()-start,r.ru_maxrss);return WIFEXITED(status)?WEXITSTATUS(status):126;}
'''


def oracle(n):
    s=SEED; total=0
    for _ in range(n):
        s=(s*MULT+INC)&MASK;a=s
        s=(s*MULT+INC)&MASK;b=s
        s=(s*MULT+INC)&MASK;c=s
        total=(total+((a&b)^((a^MASK)&c)))&MASK
    return total


def version(tool, arg="--version"):
    return subprocess.check_output([tool,arg],text=True,timeout=10).splitlines()[0]


def measured(argv,wd,helper):
    with tempfile.TemporaryFile() as output, tempfile.TemporaryFile() as errors:
        p=subprocess.run([helper,*map(str,argv)],cwd=wd,stdout=output,stderr=errors,timeout=120)
        errors.seek(0); raw=errors.read(4*1024*1024).decode('utf-8','replace')
        if p.returncode:raise RuntimeError(f'{argv[0]} failed: {raw[-4000:]}')
        m=re.search(r'DUR_BENCH_MEASURE (\d+) (\d+)\n$',raw)
        if not m:raise RuntimeError('missing native measurement marker')
        output.seek(0);stdout=output.read(4096)
        rss=int(m[2])*(1 if platform.system()=='Darwin' else 1024)
        return int(m[1]),rss,stdout


def timed(argv,wd,helper):
    duration,rss,_=measured(argv,wd,helper)
    return duration,rss


def metric(entries):
    return {'median_wall_ms':round(statistics.median(x[0] for x in entries)/1e6,3),
            'observed_wall_ms':[round(x[0]/1e6,3) for x in entries],
            'max_direct_child_rss_bytes':max(x[1] for x in entries)}


def benchmark(a):
    system,machine=platform.system(),platform.machine().lower()
    target={('Linux','x86_64'):'x86_64-linux',('Linux','aarch64'):'arm64-linux',('Darwin','arm64'):'arm64-macos'}.get((system,machine))
    if not target or not hasattr(os,'wait4'):raise ValueError('native POSIX x86_64 Linux or ARM64 Linux/macOS required')
    triple={'x86_64-linux':'x86_64-unknown-linux-gnu','arm64-linux':'aarch64-unknown-linux-gnu','arm64-macos':'arm64-apple-macosx11.0.0'}[target]
    tools={k:shutil.which(v) for k,v in [('cc',a.cc),('cpp',a.cpp),('rustc',a.rustc),('zig',a.zig)]}
    for key in ('cc','cpp','rustc'):
        if not tools[key]:raise ValueError(f'{key} missing')
    opt=a.llvm_bin/'opt';llc=a.llvm_bin/'llc'
    for x in (opt,llc):
        if not x.is_file():raise ValueError(f'{x} missing')
    with tempfile.TemporaryDirectory(prefix='genesis-bench-') as name:
        wd=Path(name)
        for fname,src in [('blend.dur',DUR),('blend.cpp',CPP),('blend.rs',RUST),('blend.zig',ZIG),('driver.c',DRIVER),('measure.c',MEASURE)]: (wd/fname).write_text(src,encoding='ascii')
        expected=oracle(a.iterations)
        modes={
            'DUR Genesis LLVM':lambda obj,ll:[ [a.dur,'llvm',wd/'blend.dur','--target',target,'--out',ll], [opt,'-passes=verify','-disable-output',ll], [llc,'-O2','-filetype=obj','-relocation-model=pic','-mtriple='+triple,ll,'-o',obj] ],
            'C++':lambda obj,ll:[[tools['cpp'],'-std=c++17','-O2','-fPIC','-c',wd/'blend.cpp','-o',obj]],
            'Rust':lambda obj,ll:[[tools['rustc'],'--edition=2021','--crate-name','blend','--crate-type=lib','--emit=obj','-C','opt-level=2','-C','panic=abort','-C','relocation-model=pic',wd/'blend.rs','-o',obj]],
        }
        if tools['zig']:
            modes['Zig']=lambda obj,ll:[[tools['zig'],'build-obj','-O','ReleaseFast','-fPIC',wd/'blend.zig','-femit-bin='+str(obj)]]
        result={}
        helper=wd/'measure';subprocess.run([tools['cc'],'-std=c11','-O2',wd/'measure.c','-o',helper],check=True,timeout=30)
        driver=wd/'driver.o';timed([tools['cc'],'-std=c11','-O2','-c',wd/'driver.c','-o',driver],wd,helper)
        for idx,(lang,commands) in enumerate(modes.items()):
            compile_times=[]; link_times=[]; exe=None
            for i in range(a.repeats):
                obj=wd/f'obj{idx}_{i}.o';ll=wd/f'ir{idx}_{i}.ll';exe=wd/f'exe{idx}_{i}'
                samples=[timed(cmd,wd,helper) for cmd in commands(obj,ll)]
                compile_times.append((sum(x[0] for x in samples),max(x[1] for x in samples)))
                link_times.append(timed([tools['cc'],driver,obj,'-o',exe],wd,helper))
            result[lang]={'compile':metric(compile_times),'link':metric(link_times),'object_bytes':obj.stat().st_size,'executable_bytes':exe.stat().st_size,'runtime_ns':[],'runtime_rss_bytes':[]}
            # Verify a warmup, then collect equal numbers of measured observations.
            for i in range(a.repeats+1):
                _,rss,raw=measured([exe,str(a.iterations)],wd,helper)
                raw=raw.decode('ascii')
                match=re.fullmatch(r'(\d+) (\d+)\n',raw)
                if not match or int(match[1])!=expected:raise RuntimeError(f'{lang} checksum differs from independent oracle')
                if i:
                    result[lang]['runtime_ns'].append(int(match[2]))
                    result[lang]['runtime_rss_bytes'].append(rss)
            result[lang]['median_ns_per_call']=round(statistics.median(result[lang]['runtime_ns'])/a.iterations,3)
        return {'scope':'one pure total i64 bitwise function, same separate C caller, no LTO, no language-wide claim', 'host':f'{system} {machine}', 'host_kernel':platform.release(),'iterations_per_run':a.iterations,'repeats':a.repeats,'expected_checksum':str(expected),'compiler_sha256':hashlib.sha256(a.dur.read_bytes()).hexdigest(),'tools':{**{k:version(v,'version' if k=='zig' else '--version') for k,v in tools.items() if v},'llvm_opt':version(opt),'llvm_llc':version(llc)},'results':result,'unavailable':[] if tools['zig'] else ['Zig toolchain absent; not compared'], 'memory_metric':'native wait4 child/descendant ru_maxrss reported by host kernel; max per command, not combined pipeline peak; runtime separate'}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--dur',type=Path,required=True);p.add_argument('--llvm-bin',type=Path,required=True)
    p.add_argument('--iterations',type=int,default=5_000_000);p.add_argument('--repeats',type=int,default=5)
    p.add_argument('--cc',default='cc');p.add_argument('--cpp',default='c++');p.add_argument('--rustc',default='rustc');p.add_argument('--zig',default='zig')
    a=p.parse_args();a.dur=a.dur.resolve(strict=True);a.llvm_bin=a.llvm_bin.resolve(strict=True)
    if not 1<=a.iterations<=20_000_000 or not 1<=a.repeats<=10:p.error('iterations/repeats outside bounded benchmark')
    print(json.dumps(benchmark(a),indent=2,sort_keys=True))

if __name__=='__main__':main()
