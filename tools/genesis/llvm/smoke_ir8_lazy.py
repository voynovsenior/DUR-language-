#!/usr/bin/env python3
"""Actual x86-64 ABI qualification; ARM64 outputs are cross-generated only."""
import argparse
from pathlib import Path
import subprocess
import tempfile

p=argparse.ArgumentParser(description=__doc__)
p.add_argument("--dur", type=Path, required=True)
p.add_argument("--llvm-bin", type=Path, required=True)
a=p.parse_args()
dur=a.dur.resolve(strict=True)
llvm=a.llvm_bin.resolve(strict=True)
fixture=Path(__file__).with_name("fixture-ir8-lazy.dur")
harness=Path(__file__).with_name("harness-ir8-lazy.c")
with tempfile.TemporaryDirectory() as d:
    work=Path(d)
    for target in ("arm64-macos","arm64-linux","x86_64-linux"):
        ir=work/(target+".ll")
        subprocess.run([dur,"typed","llvm",fixture,"--target",target,"--out",ir],check=True,timeout=60)
        subprocess.run([llvm/"opt","-passes=verify","-disable-output",ir],check=True,timeout=60)
        for opt in ("-O0","-O2"):
            obj=work/(target+opt+".o")
            subprocess.run([llvm/"llc",opt,"-filetype=obj",ir,"-o",obj],check=True,timeout=60)
            assert obj.stat().st_size>0
            if target=="x86_64-linux":
                exe=work/("harness"+opt)
                subprocess.run(["cc","-std=c11","-O0",harness,obj,"-o",exe],check=True,timeout=60)
                out=subprocess.check_output([exe],timeout=30)
                assert b"Checks passed: 121" in out, out
                print(opt, out.decode().strip())
print("242 native x86-64 ABI checks, four ARM64 cross-generated relocatables; no ARM64 execution")
