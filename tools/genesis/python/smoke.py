#!/usr/bin/env python3
"""Native Python differential checks of generated, validated Genesis IR3 source."""
import argparse
from pathlib import Path
import runpy
import subprocess
import tempfile

MIN, MAX = -(1 << 63), (1 << 63) - 1
FIXTURE = Path(__file__).resolve().parents[1] / "llvm" / "fixture-ir3.dur"


def checked(n):
    if MIN <= n <= MAX:
        return n
    raise OverflowError


def verify(namespace):
    # Independent arbitrary-precision oracle. Do not reuse the exported
    # dur_checked helper so that missing generated checks can be detected.
    ops = {
        "square": (1, lambda a: checked(a*a)),
        "equal": (2, lambda a,b: 11 if a==b else 12),
        "unequal": (2, lambda a,b: 11 if a!=b else 12),
        "less": (2, lambda a,b: 11 if a<b else 12),
        "less_equal": (2, lambda a,b: 11 if a<=b else 12),
        "greater": (2, lambda a,b: 11 if a>b else 12),
        "greater_equal": (2, lambda a,b: 11 if a>=b else 12),
        "lazy": (2, lambda a,b: checked(a*a) if a<b else checked(b*b)),
        "condtrap": (2, lambda a,b: 42 if checked(a*a)>b else 0),
        "bindbranch": (2, lambda a,b: checked(a+b) if checked(a+b)!=0 else b),
        "main": (0, lambda: 49),
    }
    edge = [MIN, MIN+1, -3_037_000_500, -3_037_000_499, -7, -1, 0,
            1, 7, 3_037_000_499, 3_037_000_500, MAX-1, MAX]
    ok = traps = 0
    for name, (arity, oracle) in ops.items():
        symbol = "dur_fn_"+name.replace("_", "_5f")
        fn = namespace[symbol]
        vectors = [()] if arity == 0 else [(v,) for v in edge] if arity == 1 else [(a,b) for a in edge for b in edge]
        for args in vectors:
            try:
                want = (0, oracle(*args))
                ok += 1
            except OverflowError:
                want = (1, None)
                traps += 1
            try:
                got = (0, fn(*args))
            except namespace["DurOverflow"]:
                got = (1, None)
            if got != want:
                raise RuntimeError(f"{name}{args}: {got} != {want}")
    print(f"PASS Python differential: {ok} values and {traps} traps.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dur", required=True, help="built dur-genesis executable")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp)/"generated.py"
        subprocess.run([args.dur, "convert", str(FIXTURE), "--to", "python", "--out", str(path)], check=True)
        verify(runpy.run_path(str(path)))


if __name__ == "__main__":
    main()
