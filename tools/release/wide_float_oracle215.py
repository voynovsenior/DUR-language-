#!/usr/bin/env python3
"""Verify ordinary 128-/256-bit integer conversions against binary precision."""
import argparse
import json
import os
from pathlib import Path
import random
import subprocess
import tempfile

KINDS = (("int128", 128, True), ("uint128", 128, False), ("uint256", 256, False))
FLOATS = (("float32", 24, 128), ("float64", 53, 1024))


def samples(bits, signed, precision):
    lower = -(1 << (bits - 1)) if signed else 0
    upper = (1 << (bits - signed)) - 1
    choices = {lower, upper, 0, 1}
    for width in {1, precision, precision + 1, 63, 64, 127, 128, bits - 1, bits}:
        pivot = 1 << width
        span = 1 << max(0, width - precision)
        for value in (pivot - 1, pivot, pivot + 1, pivot - span, pivot + span):
            choices.add(value)
            if signed:
                choices.add(-value)
    rng = random.Random(215 + bits + precision)
    for _ in range(24):
        choices.add(rng.randint(lower, upper))
        scaled = rng.getrandbits(precision) << rng.randrange(0, bits - precision + 1)
        choices.add(-scaled if signed and rng.randrange(2) else scaled)
    return sorted(n for n in choices if lower <= n <= upper)


def is_exact(value, precision, exponent_limit):
    magnitude = abs(value)
    width = magnitude.bit_length()
    if width > exponent_limit:
        return False
    return magnitude % (1 << max(0, width - precision)) == 0


def source_files(root):
    paths, observations = [], []
    for integer, width, signed in KINDS:
        for floating, precision, exponent in FLOATS:
            cases = samples(width, signed, precision)
            for start in range(0, len(cases), 28):
                lines = ["int main(){"]
                for value in cases[start:start + 28]:
                    exact = is_exact(value, precision, exponent)
                    observations.append((integer, floating, value, exact))
                    fail = -len(observations)
                    lines.append(f"{{{integer} input={value};match(cast<{floating}>(input)){{")
                    if exact:
                        lines.append(f"Result::Ok(v)=>{{{floating} expected={value}.0;"
                                     f"if(v!=expected){{return {fail};}}"
                                     f"match(cast<{integer}>(v)){{Result::Ok(back)=>{{"
                                     f"if(back!=input){{return {fail};}}}},"
                                     f"Result::Err(_)=>{{return {fail};}}}}}},"
                                     f"Result::Err(_)=>{{return {fail};}}")
                    else:
                        lines.append(f"Result::Ok(_)=>{{return {fail};}},"
                                     f"Result::Err(e)=>{{if(e!=CastError::OutOfRange){{return {fail};}}}}")
                    lines.append("}}")
                lines.append("return 42;}")
                target = root / f"{integer}-{floating}-{start}.dur"
                target.write_text("\n".join(lines) + "\n", encoding="utf-8")
                paths.append(target)
    return paths, observations


def verify(compiler, cwd):
    env = dict(os.environ, CARGO_NET_OFFLINE="true")
    env.pop("DUR_NET_ADDR", None)
    env.pop("DUR_STORAGE_ROOT", None)
    files, observations = source_files(cwd)
    out = subprocess.run([compiler, "run-batch", "--profile", "speed", *files],
                         cwd=cwd, env=env, encoding="utf-8", capture_output=True,
                         check=False, stdin=subprocess.DEVNULL, timeout=360)
    if out.returncode or out.stderr or out.stdout != "42\n" * len(files):
        failure = next((observations[-int(line) - 1] for line in out.stdout.splitlines()
                        if line.startswith("-") and line[1:].isdigit()
                        and 0 < -int(line) <= len(observations)), None)
        raise ValueError(f"wide float cast mismatch: {failure!r}; "
                         f"stdout={out.stdout[:350]!r} stderr={out.stderr[-2000:]!r}")
    return len(observations), sum(case[-1] for case in observations)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler", required=True, type=Path)
    opt = parser.parse_args()
    state = {"schema": 1, "stable_release_verified": False}
    try:
        with tempfile.TemporaryDirectory(prefix="dur215-wide-float-") as directory:
            count, exact = verify(opt.compiler.resolve(strict=True), Path(directory))
    except (OSError, ValueError, subprocess.SubprocessError) as err:
        print(json.dumps({**state, "passed": False, "error": str(err)}, sort_keys=True))
        return 2
    print(json.dumps({**state, "passed": True, "observations": count,
                      "exact_roundtrips": exact, "rejected": count-exact}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
