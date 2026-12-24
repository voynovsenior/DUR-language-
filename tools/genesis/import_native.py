#!/usr/bin/env python3
"""Compare bounded import-source fixtures with genuine checked native execution.
No user-supplied source accepted. Only the fixed templates in import-native/.
"""
import argparse
import collections
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

FIXTURES = Path(__file__).resolve().parent/"import-native"
MIN, MAX = -(1 << 63), (1 << 63)-1
EDGE = [MIN, MIN+1, -3_037_000_500, -2, -1, 0, 1, 2, 3_037_000_500, MAX-1, MAX]


def check(n):
    if n < MIN or n > MAX:
        raise OverflowError
    return n


FUNCTIONS = {
    "add": (2, lambda a,b: check(a+b)),
    "sub": (2, lambda a,b: check(a-b)),
    "mul": (2, lambda a,b: check(a*b)),
    "neg": (1, lambda a: check(-a)),
    "chained": (2, lambda a,b: check(check(a+b)-b)),
    "lazy": (2, lambda a,b: check(a*a) if a<b else check(b*b)),
    "condition": (2, lambda a,b: 7 if check(a+b)<0 else 42),
    "main": (0, lambda:42),
}


def oracle(fn, args):
    try:
        return ("value", fn(*args))
    except OverflowError:
        return ("overflow", None)


def run(argv):
    return subprocess.run(argv, capture_output=True, text=True, timeout=30)


def must(argv):
    p = run(argv)
    if p.returncode:
        raise RuntimeError(f"{argv}: {p.returncode}: {p.stderr}")
    return p.stdout


def vm(cli, source, name, args):
    argv = [cli,"run",str(source),"--function",name]
    for a in args:
        argv.extend(["--arg",str(a)])
    p = run(argv)
    if p.returncode not in (0,1):
        raise RuntimeError(f"VM unexpected status: {p.stderr}")
    obj = json.loads(p.stdout)
    if obj["outcome"]=="returned" and p.returncode==0:
        return ("value", int(obj["value"]))
    if obj["outcome"]=="trapped" and obj["trap"]["kind"]=="overflow":
        return ("overflow",None)
    raise RuntimeError(f"VM unexpected output: {obj}")


def native(executable,name,args,kind):
    p = run([str(executable),name,*map(str,args)])
    if p.returncode==0:
        if p.stderr:
            raise RuntimeError(f"native unexpected stderr: {p.stderr}")
        return ("value",int(p.stdout.strip()))
    # UBSan confirms these C inputs exercise genuinely undefined arithmetic;
    # their C semantics are not considered equivalent to DUR.
    if kind=="c" and p.returncode==1 and p.stdout=="" and "runtime error:" in p.stderr and (
        "signed integer overflow" in p.stderr or "negation of" in p.stderr
    ):
        return ("ub",None)
    # Rust uses explicit checked_* plus unwrap in both optimization modes.
    if kind=="rust" and p.returncode==101 and p.stdout=="" and "Option::unwrap()" in p.stderr:
        return ("overflow",None)
    raise RuntimeError(f"native unexpected failure: {kind}: {name}{args}: {p.returncode}: {p.stderr}")


def wrappers(d):
    # These are test-only trusted harnesses, never passed to import-source.
    c = d/"probe.c"
    c.write_text("""
#include <stdint.h>
#include <inttypes.h>
#include <stdlib.h>
#include <stdio.h>
#include <string.h>
#define main imported_main
#include "input.c"
#undef main
int main(int argc, char **argv) {
  if(argc < 2) return 2;
  int64_t a=argc>2 ? strtoimax(argv[2],0,10) : 0;
  int64_t b=argc>3 ? strtoimax(argv[3],0,10) : 0;
  int64_t out;
"""+''.join(
        ("  " if i==0 else "  else ")+f'if (!strcmp(argv[1], "{name}")) out='+("imported_main" if name=="main" else name)+"("+", ".join(("a","b")[:arity])+");\n"
        for i,(name,(arity,_)) in enumerate(FUNCTIONS.items()))+
        '  else return 2;\n  printf("%" PRId64 "\\n",out);\n  return 0;\n}\n')
    r = d/"probe.rs"
    r.write_text("""#[path="input.rs"] mod input;
fn main() {
    let args: Vec<String> = std::env::args().collect();
    let a: i64 = args.get(2).map(|s| s.parse().unwrap()).unwrap_or(0);
    let b: i64 = args.get(3).map(|s| s.parse().unwrap()).unwrap_or(0);
    let out = match args[1].as_str() {
"""+''.join(f'        "{name}" => input::{name}('+', '.join(("a","b")[:arity])+'),\n'
            for name,(arity,_) in FUNCTIONS.items())+
        '        _ => std::process::exit(2),\n    };\n    println!("{}",out);\n}\n')
    return c,r


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dur", required=True, help="built dur-genesis executable")
    parser.add_argument("--clang", default="clang")
    parser.add_argument("--rustc", default="rustc")
    args = parser.parse_args()
    print(must([args.clang,"--version"]).splitlines()[0])
    print(must([args.rustc,"--version"]).strip())
    counts = collections.Counter()
    with tempfile.TemporaryDirectory(prefix="genesis-import-native-") as tmp:
        d=Path(tmp)
        for f in ("input.c","input.rs"):
            shutil.copyfile(FIXTURES/f,d/f)
        imported={}
        for kind,suffix in (("c","c"),("rust","rs")):
            output=d/(kind+".dur")
            must([args.dur,"import-source",str(d/("input."+suffix)),"--from",kind,"--out",str(output)])
            imported[kind]=output
        c,r=wrappers(d)
        executables={}
        for mode,level in (("debug","0"),("release","2")):
            cx=d/("c-"+mode)
            rx=d/("rust-"+mode)
            must([args.clang,"-std=c11","-O"+level,"-fsanitize=undefined",
                  "-fno-sanitize-recover=all",str(c),"-o",str(cx)])
            must([args.rustc,"--edition=2021","-C","opt-level="+level,
                  "-C","overflow-checks="+("yes" if mode=="debug" else "no"),
                  str(r),"-o",str(rx)])
            executables[("c",mode)]=cx
            executables[("rust",mode)]=rx
        for name,(arity,fn) in FUNCTIONS.items():
            vectors=[()] if arity==0 else [(a,) for a in EDGE] if arity==1 else [(a,b) for a in EDGE for b in EDGE]
            for vector in vectors:
                want=oracle(fn,vector)
                for kind in ("c","rust"):
                    got=vm(args.dur,imported[kind],name,vector)
                    if got!=want:
                        raise RuntimeError(f"{kind} import VM {name}{vector}: {got} != {want}")
                    counts[kind+"_vm_"+want[0]]+=1
                    for mode in ("debug","release"):
                        got=native(executables[(kind,mode)],name,vector,kind)
                        expected=("ub",None) if kind=="c" and want[0]=="overflow" else want
                        if got!=expected:
                            raise RuntimeError(f"{kind} {mode} native {name}{vector}: {got} != {expected}")
                        counts[kind+"_"+mode+"_"+got[0]]+=1
    print(json.dumps(dict(sorted(counts.items())),indent=2))
    print("PASS defined C results, explicit checked Rust traps, and imported DUR semantics; C overflow classified as UB, not source equivalence.")


if __name__=="__main__":
    main()
