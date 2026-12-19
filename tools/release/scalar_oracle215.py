#!/usr/bin/env python3
"""Compare bounded signed scalar execution to an independent Python integer model."""
import argparse
from dataclasses import dataclass
import json
import os
from pathlib import Path
import random
import subprocess
import tempfile

MIN = -(1 << 63)
MAX = (1 << 63) - 1
MOD = 1 << 64
EDGE = (MIN, MIN + 1, -(1 << 62), -17, -3, -1, 0, 1, 2, 17, 1 << 62, MAX - 1, MAX)
GROUPS = ("add", "sub", "mul", "div", "rem", "left", "right", "and", "xor", "or")


@dataclass(frozen=True)
class Case:
    op: str
    left: int
    right: int
    expected: int

    def expression(self):
        names = {
            "add": "+", "sub": "-", "mul": "*", "div": "/", "rem": "%",
            "left": "<<", "right": ">>", "and": "&", "xor": "^", "or": "|",
        }
        if self.op in names:
            return f"a {names[self.op]} b"
        return f"{self.op}(a,b)"


def signed(word):
    return (word - MIN) % MOD + MIN


def oracle(op, a, b):
    if op == "add":
        result = a + b
    elif op == "sub":
        result = a - b
    elif op == "mul":
        result = a * b
    elif op in ("div", "rem"):
        if b == 0 or (a == MIN and b == -1):
            return None
        quotient = (abs(a) // abs(b)) * (-1 if (a < 0) != (b < 0) else 1)
        result = quotient if op == "div" else a - quotient * b
    elif op in ("left", "right"):
        if not 0 <= b < 64:
            return None
        power = 2 ** b
        result = a * power if op == "left" else a // power
    elif op in ("and", "xor", "or"):
        # Work on an unsigned 64-bit window, independent of Python's
        # infinite-width negative bitwise representation.
        a, b = a % MOD, b % MOD
        result = signed({"and": lambda: a & b, "xor": lambda: a ^ b, "or": lambda: a | b}[op]())
    elif op == "wrapping_add":
        return signed(a + b)
    elif op == "wrapping_sub":
        return signed(a - b)
    elif op == "wrapping_mul":
        return signed(a * b)
    else:
        raise ValueError(f"unknown operation: {op}")
    return result if MIN <= result <= MAX else None


def vectors(seed, total, wrapping):
    rng = random.Random(seed)
    names = GROUPS + (("wrapping_add", "wrapping_sub", "wrapping_mul") if wrapping else ())
    anchors = {
        "add": [(MIN, 1), (MAX - 1, 1)], "sub": [(MIN + 1, 1), (MAX, 0)],
        "mul": [(MIN, 1), (-3, -17)], "div": [(MIN, 1), (-17, 5)],
        "rem": [(-17, 5), (17, -5)], "left": [(-1, 63), (0, 63)],
        "right": [(MIN, 63), (-3, 1)], "and": [(MIN, -1), (-1, MAX)],
        "xor": [(MIN, -1), (MAX, -1)], "or": [(MIN, MAX), (-3, 2)],
        "wrapping_add": [(MAX, 1), (MIN, -1)],
        "wrapping_sub": [(MIN, 1), (MAX, -1)],
        "wrapping_mul": [(MAX, 2), (MIN, -1)],
    }
    out = [Case(op, a, b, oracle(op, a, b)) for op in names for a, b in anchors[op]]
    # Stay well inside source, parser, and code generation budgets.
    for i in range(len(out), total):
        op = names[i % len(names)]
        for attempt in range(48):
            take = lambda: rng.choice(EDGE) if rng.getrandbits(1) else rng.randint(MIN, MAX)
            a, b = take(), take()
            if op in ("left", "right"):
                b = rng.choice((0, 1, 2, 31, 32, 62, 63, rng.randrange(64)))
            elif op == "mul" and attempt % 2:
                a, b = rng.randint(-1_000_000_000, 1_000_000_000), rng.randint(-99, 99)
            expected = oracle(op, a, b)
            if expected is not None:
                out.append(Case(op, a, b, expected))
                break
        else:
            out.append(Case(op, 0, 1, oracle(op, 0, 1)))
    return out


def source(cases, fallback):
    used = sorted({case.op: case for case in cases}.values(), key=lambda case: case.op)
    text = []
    if fallback:
        text.append("struct OutsideScalarIr { bool unit; Option<Option<int>> witness; }")
    for case in used:
        guard = ("if (!(OutsideScalarIr{unit:true,witness:Option<Option<int>>::None}).unit) "
                 "{ return 0; } " if fallback else "")
        text.append(f"int probe_{case.op}(int a,int b){{{guard}return {case.expression()};}}")
    text.append("int main(){")
    for i, case in enumerate(cases, 1):
        text.append(f"if(probe_{case.op}({case.left},{case.right})!={case.expected}){{return -{i};}}")
    text.append(f"return {len(cases)};}}")
    return "\n".join(text) + "\n"


def invoke(compiler, args, root, env):
    return subprocess.run([compiler, *args], cwd=root, env=env, encoding="utf-8",
                          capture_output=True, timeout=220, check=False)


def confirm_path(compiler, path, label, root, env, fallback, cases):
    # Emission is also toolchain-free: assert that every generated probe
    # actually selects the intended backend before comparing execution.
    command = "emit-rust-deterministic" if label == "deterministic-verified" else "emit-rust"
    result = invoke(compiler, [command, path], root, env)
    if result.returncode or result.stderr:
        raise ValueError(f"cannot inspect emitted {label} Rust: {result.stderr[:800]}")
    for i, op in enumerate(sorted({case.op for case in cases})):
        source_name = "probe_" + op
        symbol = (f"dur_ir_fn_{i}" if command == "emit-rust-deterministic"
                  else "dur_fn_" + source_name.encode("ascii").hex())
        body_tail = result.stdout.partition(f"fn {symbol}(")[2]
        if not body_tail:
            raise ValueError(f"{label} emitted Rust omitted {source_name}")
        body = body_tail.split("\n}", 1)[0]
        if ("enum DurBlock" in body) == fallback:
            raise ValueError(f"{label} selected the wrong backend for {source_name}")


def run(compiler, cases, root, env, direct=False, direct_c11=False):
    verified, fallback = root / "verified.dur", root / "fallback.dur"
    verified.write_text(source(cases, False), encoding="utf-8")
    fallback.write_text(source(cases, True), encoding="utf-8")
    expected = f"{len(cases)}\n"
    paths = []
    for label, command, file, is_fallback in (
        ("ordinary-verified", "run", verified, False),
        ("ordinary-checked-ast", "run", fallback, True),
        ("deterministic-verified", "run-deterministic", verified, False),
    ):
        confirm_path(compiler, file, label, root, env, is_fallback, cases)
        result = invoke(compiler, [command, "--profile", "speed", file], root, env)
        if result.returncode or result.stdout != expected or result.stderr:
            witness = None
            try:
                index = -int(result.stdout.strip())
                if 1 <= index <= len(cases):
                    witness = cases[index - 1]
            except ValueError:
                pass
            raise ValueError(f"{label}: mismatch {witness!r}; status={result.returncode} "
                             f"stdout={result.stdout[:300]!r} stderr={result.stderr[:800]!r}")
        paths.append(label)
    direct_modes = []
    if direct:
        direct_modes.append(("direct-x86_64-linux", "build-direct"))
    if direct_c11:
        direct_modes.append(("direct-c11", "build-direct-c11"))
    for label, command in direct_modes:
        executable = root / (label + (".exe" if os.name == "nt" else ""))
        compiled = invoke(compiler, [command, verified, executable], root, env)
        if compiled.returncode or compiled.stderr or not executable.is_file():
            raise ValueError(f"{label} failed to build: {compiled.stderr[:800]}")
        if command == "build-direct":
            with executable.open("rb") as binary:
                if binary.read(4) != b"\x7fELF":
                    raise ValueError("the direct backend did not produce an ELF program")
        output = invoke(executable, [], root, env)
        if output.returncode or output.stderr or output.stdout != expected:
            diverged = None
            try:
                index = -int(output.stdout.strip())
                if 1 <= index <= len(cases):
                    diverged = cases[index - 1]
            except ValueError:
                pass
            raise ValueError(f"{label}: mismatch {diverged!r}; "
                             f"status={output.returncode} stdout={output.stdout[:300]!r} "
                             f"stderr={output.stderr[:800]!r}")
        paths.append(label)
    return paths


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler", required=True, type=Path)
    parser.add_argument("--seed", type=int, default=215)
    parser.add_argument("--cases", type=int, default=192)
    parser.add_argument("--wrapping", action="store_true")
    parser.add_argument("--direct", action="store_true",
                        help="also verify direct native GNU/Linux x86-64 lowering")
    parser.add_argument("--direct-c11", action="store_true",
                        help="also verify direct native lowering via a system C11 compiler")
    args = parser.parse_args()
    if not (0 <= args.seed < 2 ** 32 and 32 <= args.cases <= 256):
        parser.error("seed must be uint32; cases must be 32..256")
    state = {"schema": 1, "stable_release_verified": False, "passed": False,
             "seed": args.seed, "cases": args.cases}
    try:
        compiler = args.compiler.resolve(strict=True)
        env = dict(os.environ, CARGO_NET_OFFLINE="true")
        for key in ("DUR_NET_ADDR", "DUR_STORAGE_ROOT"):
            env.pop(key, None)
        with tempfile.TemporaryDirectory(prefix="dur-215-scalar-oracle-") as tmp:
            root = Path(tmp)
            version = invoke(compiler, ["--version"], root, env)
            if (version.returncode or version.stderr
                    or version.stdout.strip() != "DUR Next 2.1.5-dev"):
                raise ValueError("unexpected compiler version")
            cases = vectors(args.seed, args.cases, args.wrapping)
            paths = run(compiler, cases, root, env, args.direct, args.direct_c11)
        state.update(passed=True, paths=paths, observations=len(paths) * len(cases),
                     operations=sorted({case.op for case in cases}))
    except (OSError, ValueError, subprocess.SubprocessError) as err:
        state["error"] = str(err)
    print(json.dumps(state, sort_keys=True))
    return 0 if state["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
