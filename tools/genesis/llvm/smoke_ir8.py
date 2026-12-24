#!/usr/bin/env python3
"""Independent numeric/Boolean IR8 ABI checks on the host plus cross objects."""
import argparse
import ctypes
import os
from pathlib import Path
import platform
import subprocess
import tempfile
from itertools import product
from build_object import TARGET, executable
from smoke import checked, MIN, MAX

BASE=Path(__file__).resolve().parent


def count_valid(b):
    if not 0<=b<64:
        raise OverflowError
    return b


def quotient(a,b):
    if b==0 or (a==MIN and b==-1):
        raise OverflowError
    q=abs(a)//abs(b)
    return -q if (a<0)!=(b<0) else q


def select_num(t,a,b):
    k=count_valid(b)
    return checked(a*(1<<k)) if t else a//(1<<k)


def checked_pred(t,a,b):
    return int(quotient(a,b)==0) if t else 0


def logical_guard(a,b,n):
    if not a:
        return 0
    if b:
        return 1
    raise OverflowError


def verify(lib):
    # Signature is (input tuple of b/i, result type b/i, independent oracle).
    ops={
        "flip":("b","b",lambda a:int(not a)),
        "truth":("","b",lambda:1),
        "same":("bb","b",lambda a,b:int(a==b)),
        "different":("bb","b",lambda a,b:int(a!=b)),
        "signed_less":("ii","b",lambda a,b:int(a<b)),
        "signed_order":("ii","b",lambda a,b:int(a>=b)),
        "signed_greater":("ii","b",lambda a,b:int(a>b)),
        "unequal_int":("ii","b",lambda a,b:int(a!=b)),
        "cascade":("biib","b",lambda x,a,b,c:int((x==int(a<b))!=c)),
        "select_num":("bii","i",select_num),
        "checked_pred":("bii","b",checked_pred),
        "predicate_call":("bii","i",lambda t,a,b:7 if checked_pred(t,a,b) else 9),
        "numeric_call":("bii","b",lambda t,a,b:int(select_num(t,a,b)<=0)),
        "logical_guard":("bbi","b",logical_guard),
        "unused_bool":("b","b",lambda a:1),
        "add_num":("ii","i",lambda a,b:checked(a+b)),
        "sub_num":("ii","i",lambda a,b:checked(a-b)),
        "mul_num":("ii","i",lambda a,b:checked(a*b)),
        "rem_num":("ii","i",lambda a,b:a-quotient(a,b)*b),
        "neg_num":("i","i",lambda a:checked(-a)),
        "and_num":("ii","i",lambda a,b:a&b),
        "or_num":("ii","i",lambda a,b:a|b),
        "xor_num":("ii","i",lambda a,b:a^b),
        "invert_num":("i","i",lambda a:~a),
        "main":("","i",lambda:12),
    }
    ctypes_ty={"b":ctypes.c_uint8,"i":ctypes.c_int64}
    # Include every bool byte value in simple one-argument functions; mixed
    # signatures exercise valid 0/1 plus multiple invalid byte patterns.
    edge=[MIN,MIN+1,-64,-7,-1,0,1,7,63,64,MAX-1,MAX]
    booleans=[0,1,2,127,255]
    totals={"values":0,"arithmetic_faults":0,"invalid_bool_bytes":0}
    for name,(ins,out_ty,oracle) in ops.items():
        fn=getattr(lib,"dur8_"+name)
        out_type=ctypes_ty[out_ty]
        fn.argtypes=[ctypes_ty[t] for t in ins]+[ctypes.POINTER(out_type)]
        fn.restype=ctypes.c_int32
        domains=[(range(256) if ins=="b" else booleans) if t=="b" else edge for t in ins]
        for args in product(*domains):
            marker=0xa5 if out_ty=="b" else 0x7efe123455aa7722
            # Adjacent cells detect incorrect bool-vs-int output width.
            cells=(out_type*3)(marker,marker,marker)
            out=ctypes.cast(ctypes.byref(cells,ctypes.sizeof(out_type)),ctypes.POINTER(out_type))
            result=fn(*args,out)
            if any(t=="b" and v not in (0,1) for t,v in zip(ins,args)):
                want=(1,marker)
                totals["invalid_bool_bytes"]+=1
            else:
                try:
                    want=(0,oracle(*args))
                    totals["values"]+=1
                except OverflowError:
                    want=(1,marker)
                    totals["arithmetic_faults"]+=1
            if (result,cells[1])!=want or cells[0]!=marker or cells[2]!=marker:
                raise RuntimeError(f"{name}{args}: {(result,list(cells))} != {want}, with untouched neighbors")
    print("PASS IR8 native typed ABI differential: "+", ".join(f"{k}={v}" for k,v in totals.items())+
          "; correct output width and no writes on failure.")


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--dur",required=True)
    p.add_argument("--llvm-bin",type=Path)
    args=p.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        d=Path(tmp)
        for target in TARGET:
            out=d/(target+".o")
            ir=d/(target+".ll")
            subprocess.run([args.dur,"typed","llvm",str(BASE/"fixture-ir8.dur"),
                            "--target",target,"--out",str(ir)],check=True)
            opt=executable("opt",args.llvm_bin)
            llc=executable("llc",args.llvm_bin)
            subprocess.run([opt,"-passes=verify","-disable-output",str(ir)],check=True)
            subprocess.run([llc,"-O2","-filetype=obj","-relocation-model=pic",
                            "-mtriple="+TARGET[target],str(ir),"-o",str(out)],check=True)
            raw=out.read_bytes()
            if target=="arm64-macos":
                valid=raw[:4]==bytes.fromhex("cffaedfe") and int.from_bytes(raw[4:8],"little")==0x0100000c and int.from_bytes(raw[12:16],"little")==1
            else:
                valid=raw[:6]==b"\x7fELF\x02\x01" and raw[16:18]==b"\x01\0" and int.from_bytes(raw[18:20],"little")==({"arm64-linux":183,"x86_64-linux":62}[target])
            if not valid:
                raise RuntimeError("object header mismatch: "+target)
            print(f"PASS IR8 LLVM verified -> {target} relocatable ({len(raw)} bytes).")
        host={("Linux","x86_64"):"x86_64-linux",("Linux","aarch64"):"arm64-linux",("Darwin","arm64"):"arm64-macos"}.get((platform.system(),platform.machine()))
        if host is None:
            raise RuntimeError("native differential unavailable on this host")
        lib=d/"probe.so"
        subprocess.run([os.environ.get("CC","cc"),"-dynamiclib" if host=="arm64-macos" else "-shared",str(d/(host+".o")),"-o",str(lib)],check=True)
        verify(ctypes.CDLL(str(lib)))


if __name__=="__main__":
    main()
