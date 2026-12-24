#!/usr/bin/env python3
"""Verify IR7 LLVM outputs and compare checked signed shifts with an independent native ABI oracle."""
import argparse
import ctypes
import os
from pathlib import Path
import platform
import subprocess
import tempfile
from build_object import TARGET, build
from smoke import checked, MIN, MAX

BASE = Path(__file__).resolve().parent


def verify(lib):
    def count_valid(b):
        if not 0 <= b < 64:
            raise OverflowError
        return b

    def left(a,b):
        return checked(a * (1 << count_valid(b)))

    def right(a,b):
        return a // (1 << count_valid(b))

    def guard(a,b):
        return 7 if b < 0 else 9 if b > 63 else right(a,b)

    ops = {
        "left_shift": (2, left),
        "right_shift": (2, right),
        "compound": (2, lambda a,b: checked(left(a,b)+right(a,b))),
        "chained": (2, lambda a,b: right(left(a,b),b)),
        "guard": (2, guard),
        "main": (0, lambda: 7),
    }
    # Exercise every valid shift count as well as negative and oversized
    # counts, and each signed representability boundary for the left shift.
    edge = sorted({MIN, MIN+1, MAX-1, MAX, -7, -1, 0, 1, 7}
                  | {v for k in range(64)
                     for v in (-(1<<(63-k))-1, -(1<<(63-k)),
                               (1<<(63-k))-1, 1<<(63-k))
                     if MIN<=v<=MAX})
    counts = [MIN, -65, -1, *range(64), 64, 65, MAX]
    ok = traps = 0
    for name, (arity, oracle) in ops.items():
        fn = getattr(lib, "dur3_"+name)
        fn.argtypes = [ctypes.c_int64]*arity + [ctypes.POINTER(ctypes.c_int64)]
        fn.restype = ctypes.c_int32
        vectors = [()] if arity == 0 else [(v,) for v in edge] if arity == 1 else [(a,b) for a in edge for b in counts]
        for args in vectors:
            sentinel = 0x7efe123455aa7722
            out = ctypes.c_int64(sentinel)
            result = fn(*args, ctypes.byref(out))
            try:
                want = (0, oracle(*args))
                ok += 1
            except OverflowError:
                want = (1, sentinel)
                traps += 1
            if (result, out.value) != want:
                raise RuntimeError(f"{name}{args}: {(result,out.value)} != {want}")
    print(f"PASS IR7 native ABI differential: {ok} values and {traps} traps; no store on failure.")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--dur", required=True, help="built dur-genesis executable")
    p.add_argument("--llvm-bin", type=Path, help="LLVM 19 tool directory")
    args = p.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        d=Path(tmp)
        for target in TARGET:
            out=d/(target+".o")
            build(args.dur, BASE/"fixture-ir7.dur", target, out, args.llvm_bin)
            raw = out.read_bytes()
            if target == "arm64-macos":
                valid = raw[:4]==bytes.fromhex("cffaedfe") and int.from_bytes(raw[4:8], "little")==0x0100000c and int.from_bytes(raw[12:16], "little")==1
            else:
                valid = raw[:6]==b"\x7fELF\x02\x01" and raw[16:18]==b"\x01\0" and int.from_bytes(raw[18:20],"little")==({"arm64-linux":183,"x86_64-linux":62}[target])
            if not valid:
                raise RuntimeError("object header mismatch: "+target)
            print(f"PASS IR7 verified LLVM -> {target} relocatable ({len(raw)} bytes).")
        host={("Linux","x86_64"):"x86_64-linux", ("Linux","aarch64"):"arm64-linux", ("Darwin","arm64"):"arm64-macos"}.get((platform.system(), platform.machine()))
        if host is None:
            raise RuntimeError("native differential test unavailable on this host")
        lib=d/"probe.so"
        subprocess.run([os.environ.get("CC","cc"), "-dynamiclib" if host=="arm64-macos" else "-shared", str(d/(host+".o")), "-o", str(lib)], check=True)
        verify(ctypes.CDLL(str(lib)))


if __name__ == "__main__":
    main()
