#!/usr/bin/env python3
"""Functional arithmetic parity across all ordinary integer widths and code paths."""
import argparse
from dataclasses import dataclass
import json
import os
from pathlib import Path
import random
import subprocess
import tempfile

WIDTHS = [(signed, bits) for signed in (True, False)
          for bits in (8, 16, 32, 64, 128, 256) if not (signed and bits == 256)]
OPERATORS = ("+", "-", "*", "/", "%", "<<", ">>", "&", "^", "|")


@dataclass(frozen=True)
class Vector:
    operator: str
    left: int
    right: int
    value: int


def bounds(signed, bits):
    return (-(2 ** (bits - 1)), 2 ** (bits - 1) - 1) if signed else (0, 2 ** bits - 1)


def model(signed, bits, op, left, right):
    low, high = bounds(signed, bits)
    span = 2 ** bits
    if op == "+":
        expected = left + right
    elif op == "-":
        expected = left - right
    elif op == "*":
        expected = left * right
    elif op in ("/", "%"):
        if not right or (signed and left == low and right == -1):
            return None
        magnitude = abs(left) // abs(right)
        quotient = -magnitude if (left < 0) != (right < 0) else magnitude
        expected = quotient if op == "/" else left - quotient * right
    elif op == "<<":
        if not 0 <= right < bits:
            return None
        expected = left * 2 ** right
    elif op == ">>":
        if not 0 <= right < bits:
            return None
        expected = left // 2 ** right
    else:
        a, b = left % span, right % span
        if op == "&":
            word = a & b
        elif op == "|":
            word = a | b
        elif op == "^":
            word = a ^ b
        else:
            raise ValueError(f"unknown operator {op!r}")
        expected = word - span if signed and word > high else word
    return expected if low <= expected <= high else None


def vectors(signed, bits, rng):
    low, high = bounds(signed, bits)
    anchors = {
        "+": [(high - 1, 1)],
        "-": [(0 if signed else high, 1)],
        "*": [(max(low, -7), 3), (high, 1)],
        "/": [(-17 if signed else high, 5)],
        "%": [(17, -5 if signed else 5)],
        "<<": [(-1 if signed else 1, bits - 1)],
        ">>": [(low if signed else high, bits - 1)],
        "&": [(low if signed else high, high)],
        "^": [(low if signed else high, 1)],
        "|": [(low if signed else 2, high)],
    }
    out = []
    for op in OPERATORS:
        choices = list(anchors[op][:1])
        for pick in range(64):
            a = rng.randint(low, high)
            b = rng.randint(low, high)
            if op in ("<<", ">>"):
                b = rng.randrange(bits)
            if op == "*" and pick % 2:
                a = rng.randint(max(low, -15), min(high, 15))
                b = rng.randint(max(low, -7), min(high, 7))
            if model(signed, bits, op, a, b) is not None:
                choices.append((a, b))
                break
        if len(choices) == 1:
            choices.append((1, 1))
        for a, b in choices:
            expected = model(signed, bits, op, a, b)
            if expected is None:
                raise ValueError(f"oracle fixture is not representable: {signed} {bits} {op} {a} {b}")
            out.append(Vector(op, a, b, expected))
    return out


def render(seed, fallback, mode="runtime"):
    rng = random.Random(seed)
    declaration = []
    main = ["int main(){"]
    all_cases = []
    if fallback:
        declaration.append("struct Outside{bool ok;Option<Option<int>> outside;}")
    for signed, bits in WIDTHS:
        ty = ("int" if signed else "uint") + str(bits)
        name = "probe_" + ty
        declaration.append(f"int {name}(){{")
        if fallback:
            declaration.append("if(!(Outside{ok:true,outside:Option<Option<int>>::None}).ok){return 900;}")
        for vector in vectors(signed, bits, rng):
            index = len(all_cases) + 1
            if mode != "runtime":
                qualifier = "const " if mode == "constants" else ""
                declaration.append(
                    f"{{{qualifier}{ty} actual=({vector.left}){vector.operator}({vector.right});"
                    f"{ty} expected={vector.value};if(actual!=expected){{return -{index};}}}}"
                )
            else:
                declaration.append(
                    f"{{{ty} a={vector.left};{ty} b={vector.right};{ty} expected={vector.value};"
                    f"if((a{vector.operator}b)!=expected){{return -{index};}}}}"
                )
            all_cases.append((ty, vector))
        declaration.append("return 0;}")
        main.append(f"int out_{ty}={name}();if(out_{ty}!=0){{return out_{ty};}}")
    main.append(f"return {len(all_cases)};}}")
    return "\n".join(declaration + main) + "\n", all_cases


def invoke(compiler, args, dir_path, env):
    return subprocess.run([compiler, *args], cwd=dir_path, env=env, encoding="utf-8",
                          capture_output=True, timeout=250, check=False)


def verify(compiler, root, seed, mode="runtime"):
    env = dict(os.environ, CARGO_NET_OFFLINE="true")
    env.pop("DUR_NET_ADDR", None)
    env.pop("DUR_STORAGE_ROOT", None)
    paths = []
    reference = None
    for fallback in (False, True):
        data, cases = render(seed, fallback, mode)
        if reference is not None and cases != reference:
            raise ValueError("the two code paths did not receive identical witnesses")
        reference = cases
        label = "ordinary-checked-ast" if fallback else "ordinary-verified"
        path = root / (label + ".dur")
        path.write_text(data, encoding="utf-8")
        paths.append(path)
        view = invoke(compiler, ["emit-rust", path], root, env)
        if view.returncode or view.stderr:
            raise ValueError(f"{label} emit failed: {view.stderr[-1000:]!r}")
        for signed, bits in WIDTHS:
            name = "probe_" + ("int" if signed else "uint") + str(bits)
            symbol = "dur_fn_" + name.encode().hex()
            fragment = view.stdout.partition(f"fn {symbol}(")[2].split("\n}", 1)[0]
            if not fragment or ("enum DurBlock" in fragment) == fallback:
                raise ValueError(f"{name} chose the wrong native path ({label})")
    result = invoke(compiler, ["run-batch", "--profile", "speed", *paths], root, env)
    expected = f"{len(reference)}\n" * 2
    if result.returncode or result.stderr or result.stdout != expected:
        first_mismatch = None
        for line in result.stdout.splitlines():
            if line.lstrip("-").isdecimal() and -len(reference) <= int(line) < 0:
                first_mismatch = reference[-int(line) - 1]
                break
        raise ValueError(f"typed integer parity failed: {first_mismatch!r}; "
                         f"stdout={result.stdout[:350]!r} stderr={result.stderr[-1100:]!r}")
    return {"widths": len(WIDTHS), "cases": len(reference), "observations": len(reference)*2}


def verify_const_traps(compiler, root):
    candidates = []
    for signed, bits in WIDTHS:
        ty = ("int" if signed else "uint") + str(bits)
        low, high = bounds(signed, bits)
        examples = [
            ("+", high, 1, "addition overflow"),
            ("-", low, 1, "subtraction overflow"),
            ("*", high, 2, "multiplication overflow"),
            ("/", 1, 0, "division by zero"),
            ("%", 1, 0, "remainder by zero"),
            ("<<", 1, bits, "shift count out of range"),
            (">>", 1, bits, "shift count out of range"),
        ]
        if signed:
            examples += [("/", low, -1, "division overflow"), ("%", low, -1, "remainder overflow")]
        for op, left, right, message in examples:
            if model(signed, bits, op, left, right) is not None:
                raise ValueError(f"{ty} {op} negative witness is representable")
            entry = root / f"const-trap-{len(candidates)}.dur"
            entry.write_text(f"int main(){{const {ty} n=({left}){op}({right});return 0;}}", encoding="utf-8")
            candidates.append((entry, message))
    isolated = root / "no-toolchain"
    isolated.mkdir()
    env = {k: v for k, v in os.environ.items() if k.upper() not in ("PATH", "CARGO", "RUSTC")}
    env["PATH"] = str(isolated)
    for start in range(0, len(candidates), 32):
        chunk = candidates[start:start+32]
        result = invoke(compiler, ["check-batch-json", *(path for path, _ in chunk)], root, env)
        if result.returncode != 1 or result.stderr:
            raise ValueError(f"wrong constant trap batch exit: {result.returncode} {result.stderr[:300]!r}")
        data = json.loads(result.stdout)
        if data.get("schema") != 1 or data.get("ok") is not False or len(data.get("reports", [])) != len(chunk):
            raise ValueError("constant trap batch lost entry outcomes")
        for (path, message), report in zip(chunk, data["reports"], strict=True):
            info = report.get("diagnostic") or {}
            if (report.get("ok") is not False or info.get("stage") != "load"
                    or not info.get("message", "").endswith(f"const initializer: {message}")):
                raise ValueError(f"wrong diagnostic for {path.name}: {report!r}")
    return len(candidates)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler", required=True, type=Path)
    parser.add_argument("--seed", type=int, default=215)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--constants", action="store_true",
                       help="compare compile-time arithmetic and check traps without a host toolchain")
    modes.add_argument("--contextual-literals", action="store_true",
                       help="compare explicitly typed runtime arithmetic written with contextual literals")
    args = parser.parse_args()
    if not 0 <= args.seed < 2 ** 32:
        parser.error("seed must be uint32")
    state = {"schema": 1, "stable_release_verified": False, "passed": False, "seed": args.seed}
    try:
        with tempfile.TemporaryDirectory(prefix="dur-215-widths-") as tmp:
            compiler = args.compiler.resolve(strict=True)
            folder = Path(tmp)
            mode = "constants" if args.constants else "contextual" if args.contextual_literals else "runtime"
            state.update(verify(compiler, folder, args.seed, mode))
            if args.constants:
                state["compile_time_rejections"] = verify_const_traps(compiler, folder)
        state["passed"] = True
    except (OSError, ValueError, subprocess.SubprocessError) as err:
        state["error"] = str(err)
    print(json.dumps(state, sort_keys=True))
    return 0 if state["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
