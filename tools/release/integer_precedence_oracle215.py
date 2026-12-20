#!/usr/bin/env python3
"""Compare ordinary operator syntax with an independent grouping and integer model."""
import argparse
from dataclasses import dataclass
import json
import os
from pathlib import Path
import random
import subprocess
import tempfile

from scalar_oracle215 import oracle

SEED = 2150213
LEVELS = (
    (("or", "|"),),
    (("xor", "^"),),
    (("and", "&"),),
    (("left", "<<"), ("right", ">>")),
    (("add", "+"), ("sub", "-")),
    (("mul", "*"), ("div", "/"), ("rem", "%")),
)
OPS = {code: (level, spelling) for level, group in enumerate(LEVELS)
       for code, spelling in group}


@dataclass(frozen=True)
class Case:
    op1: str
    op2: str
    a: int
    b: int
    c: int
    value: int
    alternate: int

    def function(self):
        return f"probe_{self.op1}_{self.op2}"


def grouping(op1, op2, a, b, c):
    inner_left = oracle(op1, a, b)
    left = None if inner_left is None else oracle(op2, inner_left, c)
    inner_right = oracle(op2, b, c)
    right = None if inner_right is None else oracle(op1, a, inner_right)
    return (left, right) if OPS[op1][0] >= OPS[op2][0] else (right, left)


def discriminators(seed):
    rng = random.Random(seed)
    found = []
    for op1 in OPS:
        for op2 in OPS:
            seen = set()
            for _ in range(600):
                a, b, c = [rng.randint(-19, 19) for _ in range(3)]
                value, alternate = grouping(op1, op2, a, b, c)
                if value is None or alternate is None or value == alternate:
                    continue
                operands = a, b, c
                if operands in seen:
                    continue
                seen.add(operands)
                found.append(Case(op1, op2, a, b, c, value, alternate))
                if len(seen) == 3:
                    break
    return found


def source(cases, fallback):
    seen = set()
    parts = []
    # A checked scalar reference keeps this otherwise identical expression
    # outside the block renderer without adding a host dependency.
    guard = "ref int hold=ref a;if(*hold!=a){return 0;}" if fallback else ""
    for case in cases:
        name = case.function()
        if name in seen:
            continue
        seen.add(name)
        left, right = OPS[case.op1][1], OPS[case.op2][1]
        parts.append(f"int {name}(int a,int b,int c){{{guard}return a {left} b {right} c;}}")
    parts.append("int main(){")
    for index, case in enumerate(cases, 1):
        parts.append(f"if({case.function()}({case.a},{case.b},{case.c})!={case.value})"
                     f"{{return -{index};}}")
    parts.append(f"return {len(cases)};}}")
    return "\n".join(parts) + "\n"


def invoke(compiler, cwd, args, env):
    return subprocess.run([compiler, *args], cwd=cwd, env=env, encoding="utf-8",
                          capture_output=True, stdin=subprocess.DEVNULL, timeout=220)


def run(compiler, root, seed):
    cases = discriminators(seed)
    probes = {case.function() for case in cases}
    env = dict(os.environ, CARGO_NET_OFFLINE="true")
    env.pop("DUR_NET_ADDR", None)
    env.pop("DUR_STORAGE_ROOT", None)
    expected = f"{len(cases)}\n"
    ir = root / "verified.dur"
    ast = root / "fallback.dur"
    ir.write_text(source(cases, False), encoding="utf-8")
    ast.write_text(source(cases, True), encoding="utf-8")
    for path, want in ((ir, "verified-ir"), (ast, "checked-ast")):
        report = invoke(compiler, root, ["plan-native-json", path], env)
        if report.returncode or report.stderr:
            raise ValueError(f"{path.name}: native lowering observation failed: {(report.stderr or report.stdout)[:500]}")
        functions = json.loads(report.stdout)["functions"]
        kinds = {row["name"]: row["lowering"] for row in functions if row["name"] in probes}
        if kinds != dict.fromkeys(probes, want):
            raise ValueError(f"{path.name}: native lowering differs from intended {want}")
    for command, path in (("run", ir), ("run", ast), ("run-deterministic", ir)):
        out = invoke(compiler, root, [command, "--profile", "speed", path], env)
        if (out.returncode, out.stdout, out.stderr) != (0, expected, ""):
            index = out.stdout.strip()
            witness = None
            if index.startswith("-") and index[1:].isdigit() and 0 < -int(index) <= len(cases):
                witness = cases[-int(index) - 1]
            raise ValueError(f"{command} {path.name}: {witness!r}, "
                             f"exit {out.returncode}; stdout={out.stdout[:100]!r}; stderr={out.stderr[:500]!r}")
    # Exact first-trap and no-trap controls for a grouping distinction which
    # cannot be detected by mathematical addition alone.
    trap = root / "left-overflow.dur"
    safe = root / "explicit-right.dur"
    trap.write_text("int main(){int hi=9223372036854775807;return hi+1+-1;}", encoding="utf-8")
    safe.write_text("int main(){int hi=9223372036854775807;return hi+(1+-1);}", encoding="utf-8")
    for path, want in [(trap, (1, "", "DUR: arithmetic trap: addition overflow\n")),
                       (safe, (0, "9223372036854775807\n", ""))]:
        binary = path.with_suffix(".exe" if os.name == "nt" else "")
        built = invoke(compiler, root, ["build", "--profile", "speed", path, binary], env)
        if built.returncode:
            raise ValueError(f"{path.name}: native build failed: {built.stderr[:500]}")
        out = subprocess.run([binary], cwd=root, env=env, encoding="utf-8",
                             stdin=subprocess.DEVNULL, capture_output=True, timeout=20)
        if (out.returncode, out.stdout, out.stderr) != want:
            raise ValueError(f"{path.name}: returned {out.returncode}, {out.stdout!r}, {out.stderr!r}")
    return {"discriminators": len(cases), "ordered_operator_pairs": len(probes),
            "compared_execution_paths": 3, "overflow_controls": 2}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler", type=Path, required=True)
    parser.add_argument("--seed", type=int, default=SEED)
    args = parser.parse_args()
    state = {"schema": 1, "stable_release_verified": False, "seed": args.seed}
    try:
        with tempfile.TemporaryDirectory(prefix="dur215-precedence-") as work:
            result = run(args.compiler.resolve(strict=True), Path(work), args.seed)
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as err:
        print(json.dumps({**state, "passed": False, "error": str(err)}, sort_keys=True))
        return 2
    print(json.dumps({**state, **result, "passed": True}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
