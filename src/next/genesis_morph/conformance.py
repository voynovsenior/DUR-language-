"""Portable C11 helper check against a Python unbounded-integer oracle."""
from pathlib import Path
import ctypes
import os
import random
import subprocess
import tempfile

ROOT = Path(__file__).parent
LO, HI = -(1 << 63), (1 << 63) - 1
with tempfile.TemporaryDirectory() as work:
    src, lib = Path(work) / "checked.c", Path(work) / "checked.so"
    wrappers = []
    for op in ("add", "sub", "mul", "neg"):
        args = "a" if op == "neg" else "a,b"
        wrappers.append(f"dur_result test_{op}({','.join('int64_t ' + x for x in args.split(','))}) {{ return dur_{op}({args}); }}")
    src.write_text((ROOT / "checked.c.inc").read_text() + "\n".join(wrappers))
    subprocess.run([os.environ.get("CC", "cc"), "-std=c11", "-O2", "-Wall", "-Wextra", "-Werror",
                    "-fPIC", "-shared", str(src), "-o", str(lib)], check=True)
    class Result(ctypes.Structure):
        _fields_ = [("ok", ctypes.c_bool), ("value", ctypes.c_int64)]
    dll = ctypes.CDLL(str(lib))
    edges = [LO, LO+1, LO//2-1, LO//2, -3037000500, -3037000499, -3, -2, -1,
             0, 1, 2, 3, 3037000499, 3037000500, HI//2, HI//2+1, HI-1, HI]
    rng = random.Random(24891)
    cases = [(a,b) for a in edges for b in edges]
    cases += [(rng.randint(LO, HI), rng.randint(LO, HI)) for _ in range(4096)]
    for op, oracle in (("add", lambda a,b: a+b), ("sub", lambda a,b: a-b),
                       ("mul", lambda a,b: a*b), ("neg", lambda a,b: -a)):
        fn = getattr(dll, "test_"+op)
        fn.restype = Result
        fn.argtypes = [ctypes.c_int64] * (1 if op == "neg" else 2)
        for a,b in cases:
            expected = oracle(a,b)
            actual = fn(a) if op == "neg" else fn(a,b)
            assert actual.ok == (LO <= expected <= HI), (op, a, b, expected, actual.ok)
            assert not actual.ok or actual.value == expected, (op, a, b, expected, actual.value)
    print(f"PASS: {len(cases)*4} C11 checked arithmetic comparisons")
