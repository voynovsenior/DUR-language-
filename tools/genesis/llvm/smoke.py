#!/usr/bin/env python3
"""Independent scope-limited Turbo cross-object and native differential acceptance test."""
import argparse
import ctypes
import os
from pathlib import Path
import platform
import random
import subprocess
import tempfile
from build_object import TARGET, build

BASE = Path(__file__).resolve().parent
MIN, MAX = -(1 << 63), (1 << 63) - 1


def checked(n):
    if MIN <= n <= MAX:
        return n
    raise OverflowError


def verify(lib):
    # Python arbitrary-precision reference, checks at each DUR operation, including
    # intermediates that would cancel out in an algebraically simplified expression.
    ops = {
        "identity": (1, lambda a: a),
        "constant": (0, lambda: 42),
        "sum": (2, lambda a, b: checked(a+b)),
        "difference": (2, lambda a, b: checked(a-b)),
        "product": (2, lambda a, b: checked(a*b)),
        "opposite": (1, lambda a: checked(-a)),
        "nested": (2, lambda a, b: checked(checked(a+b)*checked(a-b))),
        "cancel": (2, lambda a, b: checked(checked(a+b)-b)),
    }
    rng = random.Random(331)
    edge = [MIN, MIN+1, -3_037_000_500, -1, 0, 1, 3_037_000_500, MAX-1, MAX]
    pairs = [(a, b) for a in edge for b in edge]
    pairs += [(rng.randint(MIN, MAX), rng.randint(MIN, MAX)) for _ in range(32)]
    ok = traps = 0
    for name, (arity, oracle) in ops.items():
        fn = getattr(lib, "dur3_"+name)
        fn.argtypes = [ctypes.c_int64]*arity + [ctypes.POINTER(ctypes.c_int64)]
        fn.restype = ctypes.c_int32
        vectors = [()] if arity == 0 else [(v,) for v in edge] if arity == 1 else pairs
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
    print(f"PASS native ABI differential: {ok} values and {traps} traps; no store on failure.")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--dur", required=True, help="built dur-genesis executable")
    p.add_argument("--llvm-bin", type=Path, help="LLVM 19 tool directory")
    args = p.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        d=Path(tmp)
        for target in TARGET:
            out=d/(target+".o")
            build(args.dur, BASE/"fixture.dur", target, out, args.llvm_bin)
            raw = out.read_bytes()
            if target == "arm64-macos":
                valid = raw[:4]==bytes.fromhex("cffaedfe") and int.from_bytes(raw[4:8], "little")==0x0100000c and int.from_bytes(raw[12:16], "little")==1
            else:
                valid = raw[:6]==b"\x7fELF\x02\x01" and raw[16:18]==b"\x01\0" and int.from_bytes(raw[18:20],"little")==({"arm64-linux":183,"x86_64-linux":62}[target])
            if not valid:
                raise RuntimeError("object header mismatch: "+target)
            print(f"PASS verified LLVM IR -> {target} relocatable ({len(raw)} bytes).")
        host={("Linux","x86_64"):"x86_64-linux", ("Linux","aarch64"):"arm64-linux", ("Darwin","arm64"):"arm64-macos"}.get((platform.system(), platform.machine()))
        if host is None:
            raise RuntimeError("native differential test unavailable on this host")
        lib=d/"probe.so"
        subprocess.run([os.environ.get("CC","cc"), "-dynamiclib" if host=="arm64-macos" else "-shared", str(d/(host+".o")), "-o", str(lib)], check=True)
        verify(ctypes.CDLL(str(lib)))


if __name__ == "__main__":
    main()
