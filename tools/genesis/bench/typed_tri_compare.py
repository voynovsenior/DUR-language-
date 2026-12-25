#!/usr/bin/env python3
"""Two actual native IR8 bitwise kernels; same ABI/driver, not a language ranking."""
import argparse, hashlib, json, os, platform, re, shutil, statistics, subprocess, tempfile
from pathlib import Path
import bitwise_compare as support

KERNELS={
    "majority":("(a&b)|(b&c)|(a&c)", "(a&b)|(b&c)|(a&c)", "(a&b)|(b&c)|(a&c)",lambda a,b,c:(a&b)|(b&c)|(a&c)),
    "mask":("(a&c)|(b&~c)", "(a&c)|(b&~c)", "(a&c)|(b&!c)",lambda a,b,c:(a&c)|(b&(c^support.MASK))),
}

def oracle(n, fn):
    s=support.SEED; total=0
    for _ in range(n):
        vals=[]
        for _ in range(3):
            s=(s*support.MULT+support.INC)&support.MASK
            vals.append(s)
        total=(total+fn(*vals))&support.MASK
    return total

def run(a):
    if (platform.system(),platform.machine())!=("Linux","x86_64"):
        raise ValueError("this benchmark is scoped to native Linux x86_64")
    cc,cpp,rustc=(shutil.which(x) for x in (a.cc,a.cpp,a.rustc))
    if not all((cc,cpp,rustc)):raise ValueError("native cc, c++ and rustc required")
    opt,llc=a.llvm_bin/"opt",a.llvm_bin/"llc"
    if not all(p.is_file() for p in (opt,llc)):raise ValueError("LLVM opt and llc required")
    triple="x86_64-unknown-linux-gnu"
    report={"scope":"two total IR8 i64 bitwise kernels; same separate C ABI driver; optimized -O2, no LTO; limited shared-host measurement","host":"Linux x86_64","kernel":platform.release(),"iterations_per_run":a.iterations,"repeats":a.repeats,"compiler_sha256":hashlib.sha256(a.dur.read_bytes()).hexdigest(),"tools":{k:support.version(v) for k,v in (("cc",cc),("cpp",cpp),("rustc",rustc),("llvm_opt",opt),("llvm_llc",llc))},"memory_metric":"wait4 ru_maxrss reported by host kernel; max command rather than total pipeline RSS","kernels":{}}
    with tempfile.TemporaryDirectory(prefix="dur-typed-tri-bench-") as temp:
        wd=Path(temp)
        for name,(dur,cp,rs,oracle_fn) in KERNELS.items():
            root=wd/name;root.mkdir()
            (root/"kernel.dur").write_text(f"int kernel(int a,int b,int c){{return {dur};}}\nint main(){{return 0;}}\n")
            (root/"kernel.cpp").write_text('#include <cstdint>\nextern "C" std::int32_t dur8_kernel(std::int64_t a,std::int64_t b,std::int64_t c,std::int64_t* out){*out='+cp+';return 0;}\n')
            (root/"kernel.rs").write_text('#![no_std]\n#[no_mangle]\npub extern "C" fn dur8_kernel(a:i64,b:i64,c:i64,out:*mut i64)->i32 {unsafe{out.write('+rs+');} 0}\n')
            (root/"driver.c").write_text(support.DRIVER.replace("dur3_blend","dur8_kernel"))
            (root/"measure.c").write_text(support.MEASURE)
            helper=root/"measure"
            subprocess.run([cc,"-std=c11","-O2",root/"measure.c","-o",helper],check=True,timeout=30)
            driver=root/"driver.o"
            support.timed([cc,"-std=c11","-O2","-c",root/"driver.c","-o",driver],root,helper)
            expected=oracle(a.iterations,oracle_fn)
            out={"expected_checksum":str(expected),"results":{}}
            modes={
                "DUR IR8 + LLVM":lambda obj,ir,optir: [[a.dur,"typed","llvm",root/"kernel.dur","--target","x86_64-linux","--out",ir],[opt,"-passes=default<O2>","-S",ir,"-o",optir],[llc,"-O2","-filetype=obj","-relocation-model=pic","-mtriple="+triple,optir,"-o",obj]],
                "C++17":lambda obj,ir,optir:[[cpp,"-std=c++17","-O2","-fPIC","-c",root/"kernel.cpp","-o",obj]],
                "Rust":lambda obj,ir,optir:[[rustc,"--edition=2021","--crate-name","kernel","--crate-type=lib","--emit=obj","-C","opt-level=2","-C","panic=abort","-C","relocation-model=pic",root/"kernel.rs","-o",obj]]
            }
            executables={}
            for idx,(lang,cmds) in enumerate(modes.items()):
                comp=[];link=[]
                for i in range(a.repeats):
                    obj=root/f"obj{idx}_{i}.o";ir=root/f"ir{idx}_{i}.ll";optir=root/f"opt{idx}_{i}.ll";exe=root/f"exe{idx}_{i}"
                    measured=[support.timed(c,root,helper) for c in cmds(obj,ir,optir)]
                    comp.append((sum(x[0] for x in measured),max(x[1] for x in measured)))
                    link.append(support.timed([cc,driver,obj,"-o",exe],root,helper))
                executables[lang]=exe
                out["results"][lang]={"compile":support.metric(comp),"link":support.metric(link),"object_bytes":obj.stat().st_size,"executable_bytes":exe.stat().st_size,"runtime_ns":[],"runtime_rss_bytes":[]}
            # Rotate per-repeat to reduce systematic run-order bias.
            order=list(executables)
            for i in range(a.repeats+1):
                for lang in order[i%len(order):]+order[:i%len(order)]:
                    _,rss,raw=support.measured([executables[lang],str(a.iterations)],root,helper)
                    m=re.fullmatch(r"(\d+) (\d+)\n",raw.decode("ascii"))
                    if not m or int(m[1])!=expected:raise RuntimeError(f"{name}/{lang}: checksum mismatch")
                    if i:
                        out["results"][lang]["runtime_ns"].append(int(m[2]))
                        out["results"][lang]["runtime_rss_bytes"].append(rss)
            for values in out["results"].values():values["median_ns_per_call"]=round(statistics.median(values["runtime_ns"])/a.iterations,3)
            report["kernels"][name]=out
    return report

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--dur",type=Path,required=True);p.add_argument("--llvm-bin",type=Path,required=True);p.add_argument("--iterations",type=int,default=2000000);p.add_argument("--repeats",type=int,default=5);p.add_argument("--cc",default="cc");p.add_argument("--cpp",default="c++");p.add_argument("--rustc",default="rustc")
    a=p.parse_args();a.dur=a.dur.resolve(strict=True);a.llvm_bin=a.llvm_bin.resolve(strict=True)
    if not 1<=a.iterations<=20_000_000 or not 1<=a.repeats<=10:p.error("iterations or repeats outside bounds")
    print(json.dumps(run(a),indent=2,sort_keys=True))
if __name__=="__main__":main()
