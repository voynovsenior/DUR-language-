#!/usr/bin/env python3
"""Independent, bounded, solver-relative QF_BV equivalence of typed i64 leaves."""
import argparse
import base64
import ctypes
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import resource
import selectors
import signal
import subprocess
import sys
import tempfile
import time

import sentinel
import verify_ir_equivalence as scalar
import verify_source

PROFILE = "dur3-l4-ir8-i64-qfbv-z3-v1"
SCOPE = ("Pure selected canonical typed i64 linear expression leaves; equal returned value "
         "or first arithmetic trap category for all positional i64 inputs. Solver-relative, "
         "not a certificate; no source, native, whole-program, fuel, or trace proof.")
Z3_SHA256 = "7accc397d4ac387468b09489bdaff9d82bfac4ca6a7e339b8fbb2167edf9c1c0"
Z3_VERSION = "4.13.3.0"
DEFAULT_Z3 = Path("/usr/lib/x86_64-linux-gnu/libz3.so.4")
MAX_LIBRARY = 64 * 1024 * 1024
MAX_OPS = 128
MAX_ARGS = 4
MAX_SMT = 131072
MAX_WORKER_INPUT = 1024 * 1024
MAX_OUTPUT = 16384
MAX_TIMEOUT_MS = 5000
MIN, MAX = -(1 << 63), (1 << 63) - 1
MASK = (1 << 64) - 1
require = sentinel.require

def digest(data):
    return hashlib.sha256(data).hexdigest()

def bv(n, width=64):
    return f"(_ bv{n & ((1 << width)-1)} {width})"

OK, OVERFLOW, ZERO, SHIFT = [bv(i,2) for i in range(4)]

def term(op,a,b=None):
    """SMT total expression plus its own checked-operation failure status."""
    if op == "neg":
        return f"(bvneg {a})", f"(ite (= {a} {bv(MIN)}) {OVERFLOW} {OK})"
    if op == "bitnot":
        return f"(bvnot {a})", OK
    if op in ("add","sub","mul"):
        v=f"(bv{op} {a} {b})"
        wide=f"(bv{op} ((_ sign_extend 64) {a}) ((_ sign_extend 64) {b}))"
        return v,f"(ite (= {wide} ((_ sign_extend 64) {v})) {OK} {OVERFLOW})"
    if op in ("div","rem"):
        v=f"(bvs{op} {a} {b})"
        return v,(f"(ite (= {b} {bv(0)}) {ZERO} "
                  f"(ite (and (= {a} {bv(MIN)}) (= {b} {bv(-1)})) {OVERFLOW} {OK}))")
    if op in ("bitand","bitor","bitxor"):
        return f"(bv{op[3:]} {a} {b})",OK
    if op in ("shl","shr"):
        v=f"(bv{'shl' if op=='shl' else 'ashr'} {a} {b})"
        inner=f"(ite (= (bvashr {v} {b}) {a}) {OK} {OVERFLOW})" if op=="shl" else OK
        return v,f"(ite (bvugt {b} {bv(63)}) {SHIFT} {inner})"
    raise sentinel.Unknown("unsupported arithmetic")

def parse(ir,function):
    version,(count,ops)=scalar.parse(ir,function)
    require(version==8 and count<=MAX_ARGS and len(ops)<=MAX_OPS,"SMT profile bounds")
    return count,ops

def encode(rows,side):
    stack=[]; out=[]
    for pc,row in enumerate(rows):
        op=row[0]
        if op in ("const","arg"):
            stack.append((bv(row[1]) if op=="const" else f"a{row[1]}",OK))
        else:
            if op in scalar.UNARY:
                a,ae=stack.pop()
                value,own=term(op,a)
                error=f"(ite (distinct {ae} {OK}) {ae} {own})"
            else:
                b,be=stack.pop(); a,ae=stack.pop()
                value,own=term(op,a,b)
                error=f"(ite (distinct {ae} {OK}) {ae} (ite (distinct {be} {OK}) {be} {own}))"
            v,e=f"{side}v{pc}",f"{side}e{pc}"
            out.extend((f"(define-fun {v} () (_ BitVec 64) {value})",f"(define-fun {e} () (_ BitVec 2) {error})"))
            stack.append((v,e))
    require(len(stack)==1,"invalid SMT stack")
    return out,stack.pop()

def query(before,after,function,timeout):
    n,left=parse(before,function); m,right=parse(after,function)
    require(n==m,"signature mismatch")
    require(type(timeout) is int and 1<=timeout<=MAX_TIMEOUT_MS,"timeout outside bound")
    lines=["(set-logic QF_BV)",f"(set-option :timeout {timeout})","(set-option :produce-models true)"]
    lines += [f"(declare-const a{i} (_ BitVec 64))" for i in range(n)]
    l,(lv,le)=encode(left,"l"); r,(rv,re_)=encode(right,"r")
    lines+=l+r+[f"(assert (or (distinct {le} {re_}) (and (= {le} {OK}) (= {re_} {OK}) (distinct {lv} {rv}))))","(check-sat)"]
    smt=("\n".join(lines)+"\n").encode("ascii")
    require(len(smt)<=MAX_SMT,"SMT size bound")
    return smt,n,left,right

def concrete(rows,args):
    stack=[]
    for row in rows:
        op=row[0]
        if op in ("const","arg"):
            stack.append(row[1] if op=="const" else args[row[1]])
            continue
        b=None
        if op not in scalar.UNARY:
            b=stack.pop()
        a=stack.pop()
        v=scalar.checked_constant(op,a,b)
        if v is None:
            if op in ("div","rem") and b==0: kind="division_by_zero"
            elif op in ("shl","shr") and not 0<=b<=63: kind="invalid_shift"
            else: kind="overflow"
            return "trapped",kind
        stack.append(v)
    return "returned",stack[0]

def bounded_run(command,timeout,*,cwd=None,env=None,payload=None):
    """Bound child output, wall-time and process-group lifetime."""
    with tempfile.TemporaryFile() as inp:
        if payload: inp.write(payload)
        inp.seek(0)
        with subprocess.Popen(command,stdin=inp,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,
                              cwd=cwd,env=env,start_new_session=True) as proc:
            try:
                output=bytearray(); end=time.monotonic()+timeout
                with selectors.DefaultSelector() as sel:
                    sel.register(proc.stdout,selectors.EVENT_READ)
                    while True:
                        remaining=end-time.monotonic()
                        require(remaining>0,"child timeout")
                        require(sel.select(remaining),"child timeout")
                        chunk=os.read(proc.stdout.fileno(),4096)
                        if not chunk: break
                        output+=chunk
                        require(len(output)<=MAX_OUTPUT,"child output bound")
                    proc.wait(timeout=max(0.01,end-time.monotonic()))
                return proc.returncode,bytes(output)
            finally:
                if proc.poll() is None:
                    try: os.killpg(proc.pid,signal.SIGKILL)
                    except ProcessLookupError: pass

def solve_worker(payload):
    require(platform.system()=="Linux" and platform.machine()=="x86_64","unsupported solver host")
    require(len(payload)<=MAX_WORKER_INPUT,"solver request bound")
    req=json.loads(payload)
    before=base64.b64decode(req["before"],validate=True)
    after=base64.b64decode(req["after"],validate=True)
    smt,n,_,_=query(before,after,req["function"],req["timeout"])
    blob=sentinel.read_bounded(Path(req["library"]),MAX_LIBRARY,"solver")
    require(digest(blob)==Z3_SHA256,"solver binary hash mismatch")
    with tempfile.TemporaryDirectory() as tmp:
        path=Path(tmp)/"libz3.so.4"; path.write_bytes(blob)
        lib=ctypes.CDLL(str(path))
        lib.Z3_get_full_version.restype=ctypes.c_char_p
        version=lib.Z3_get_full_version().decode("ascii")
        require(version==Z3_VERSION,"solver version mismatch")
        lib.Z3_mk_config.restype=ctypes.c_void_p
        lib.Z3_mk_context.argtypes=[ctypes.c_void_p]; lib.Z3_mk_context.restype=ctypes.c_void_p
        lib.Z3_del_config.argtypes=[ctypes.c_void_p]
        lib.Z3_del_context.argtypes=[ctypes.c_void_p]
        lib.Z3_eval_smtlib2_string.argtypes=[ctypes.c_void_p,ctypes.c_char_p]
        lib.Z3_eval_smtlib2_string.restype=ctypes.c_char_p
        cfg=lib.Z3_mk_config(); ctx=lib.Z3_mk_context(cfg); lib.Z3_del_config(cfg)
        try:
            status=lib.Z3_eval_smtlib2_string(ctx,smt).decode("ascii").strip()
            require(status in ("sat","unsat","unknown"),"unexpected solver result")
            model=[]
            if status=="sat" and n:
                values=lib.Z3_eval_smtlib2_string(ctx,("(get-value ("+" ".join(f"a{i}" for i in range(n))+"))").encode()).decode("ascii")
                matches=re.findall(r"\(a([0-9]+) (#x[0-9a-f]{16}|#b[01]{64})\)",values)
                require(len(matches)==n and [int(i) for i,_ in matches]==list(range(n)),"unexpected solver model")
                for _,v in matches:
                    x=int(v[2:],16 if v[1]=="x" else 2)
                    model.append(x if x<=MAX else x-(1<<64))
            return {"status":status,"model":model,"query_sha256":digest(smt),"z3_version":version}
        finally:
            lib.Z3_del_context(ctx)

def run_solver(before,after,function,library,timeout):
    payload=json.dumps({"before":base64.b64encode(before).decode(),"after":base64.b64encode(after).decode(),
                        "function":function,"library":str(Path(library).resolve()),"timeout":timeout}).encode()
    code,out=bounded_run([sys.executable,str(Path(__file__).resolve()),"--_solver-worker"],timeout/1000+3,
                         env={"PATH":"/usr/bin:/bin","LANG":"C","LC_ALL":"C","PYTHONNOUSERSITE":"1"},payload=payload)
    require(code==0,"solver worker refused or failed")
    return json.loads(out)

def vm_outcome(dur,ir,function,args):
    # Snapshot exact trusted executable and artifact; execute only typed VM.
    blob=sentinel.read_bounded(Path(dur),verify_source.COMPILER_LIMIT,"compiler")
    with tempfile.TemporaryDirectory() as tmp:
        exe=Path(tmp)/"dur-genesis"; exe.write_bytes(blob); exe.chmod(0o700)
        program=Path(tmp)/"program.durir"; program.write_bytes(ir)
        cmd=[str(exe),"typed","run",str(program),"--function",function,"--fuel","65536","--trace","0"]
        for a in args: cmd+=["--arg",str(a)]
        code,out=bounded_run(cmd,10,cwd=tmp)
        require(code==0,"trusted VM failed")
        result=json.loads(out)
        require(result.get("profile")=="genesis-typed-vm-v1","unexpected VM profile")
        if result.get("outcome")=="returned":
            v=result.get("value",{}).get("int")
            require(isinstance(v,str) and re.fullmatch(r"0|-?[1-9][0-9]{0,18}",v) and MIN<=int(v)<=MAX,"invalid VM value")
            return "returned",int(v)
        if result.get("outcome")=="trapped":
            kind=result.get("trap",{}).get("kind")
            require(kind in ("overflow","division_by_zero","invalid_shift"),"unexpected VM trap")
            return "trapped",kind
        raise sentinel.Unknown("unexpected VM outcome")

def compare(before,after,function="main",*,library=DEFAULT_Z3,dur=None,timeout=2000):
    report={"profile":PROFILE,"scope":SCOPE,"status":"UNKNOWN"}
    try:
        smt,n,left,right=query(before,after,function,timeout)
        solved=run_solver(before,after,function,library,timeout)
        require(solved["query_sha256"]==digest(smt) and solved["z3_version"]==Z3_VERSION,"solver response mismatch")
        report.update(query_sha256=digest(smt),z3_sha256=Z3_SHA256,z3_version=Z3_VERSION)
        if solved["status"]=="unsat":
            report.update(status="SOLVER_UNSAT_EQUIVALENT",kind="solver-relative-qfbv-unsat-no-certificate")
        elif solved["status"]=="sat":
            args=solved["model"]
            require(len(args)==n and all(type(x) is int and MIN<=x<=MAX for x in args),"invalid model")
            a,b=concrete(left,args),concrete(right,args)
            require(a!=b,"solver model mismatch")
            require(dur is not None,"SAT requires trusted actual DUR VM witness")
            require(vm_outcome(dur,before,function,args)==a and vm_outcome(dur,after,function,args)==b,"VM witness mismatch")
            report.update(status="CHECKED_COUNTEREXAMPLE",args=[str(x) for x in args],before=list(a),after=list(b))
        else:
            report["reason"]="solver unknown"
    except (sentinel.Unknown,OSError,ValueError,TypeError,KeyError,UnicodeError,subprocess.SubprocessError) as e:
        report["reason"]=str(e)[:256]
    return report

def compare_files(before,after,function="main",**kwargs):
    try:
        return compare(sentinel.read_bounded(Path(before),sentinel.MAX_IR,"before IR"),
                       sentinel.read_bounded(Path(after),sentinel.MAX_IR,"after IR"),function,**kwargs)
    except (sentinel.Unknown,OSError) as exc:
        return {"profile":PROFILE,"scope":SCOPE,"status":"UNKNOWN","reason":str(exc)[:256]}

def main():
    if sys.argv[1:]==["--_solver-worker"]:
        try:
            resource.setrlimit(resource.RLIMIT_AS,(1024**3,1024**3))
            resource.setrlimit(resource.RLIMIT_CPU,(8,8))
            print(json.dumps(solve_worker(sys.stdin.buffer.read(MAX_WORKER_INPUT+1))))
            return 0
        except Exception:
            return 2
    p=argparse.ArgumentParser(description=SCOPE)
    p.add_argument("before",type=Path); p.add_argument("after",type=Path)
    p.add_argument("--function",default="main"); p.add_argument("--z3-library",type=Path,default=DEFAULT_Z3)
    p.add_argument("--dur",type=Path); p.add_argument("--timeout-ms",type=int,default=2000)
    args=p.parse_args()
    report=compare_files(args.before,args.after,args.function,library=args.z3_library,dur=args.dur,timeout=args.timeout_ms)
    print(json.dumps(report,sort_keys=True))
    return {"SOLVER_UNSAT_EQUIVALENT":0,"CHECKED_COUNTEREXAMPLE":3}.get(report["status"],2)

if __name__=="__main__":
    sys.exit(main())
