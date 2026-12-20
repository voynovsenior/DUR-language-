#!/usr/bin/env python3
"""Check metered transaction compound arithmetic against exact signed integers."""
import argparse
from itertools import product
import json
import os
from pathlib import Path
import random
import struct
import subprocess
import tempfile


SEED = 2150205
MIN, MAX = -(1 << 63), (1 << 63) - 1
OPS = "+-*/%"
PROFILE = "dur3-args-v1"


def reference(op, left, right):
    if op in "/%":
        if right == 0:
            return 3, None
        if left == MIN and right == -1:
            return 2, None
        division = abs(left) // abs(right)
        quotient = -division if (left < 0) != (right < 0) else division
        return 0, quotient if op == "/" else left - quotient * right
    value = {"+": left + right, "-": left - right, "*": left * right}[op]
    return (0, value) if MIN <= value <= MAX else (2, None)


def source_pairs():
    boundaries = [MIN, MIN + 1, -(1 << 32), -42, -2, -1,
                  0, 1, 2, 42, 1 << 32, MAX - 1, MAX]
    yields = list(product(boundaries, repeat=2))
    rng = random.Random(SEED)
    for _ in range(32):
        yields.append((rng.randint(MIN, MAX), rng.randint(-1_000_000, 1_000_000)))
    return yields


def snapshot(value):
    return struct.pack("<4sIq", b"D3S1", 1, value)


def checked(tool, args, folder, env):
    result = subprocess.run([tool, *args], cwd=folder, env=env, stdin=subprocess.DEVNULL,
                            capture_output=True, timeout=15, check=False)
    if result.returncode or result.stderr or len(result.stdout) > 1024:
        raise ValueError(f"{args[0]}: exit {result.returncode}, stderr={result.stderr[:400]!r}")
    return result.stdout


def verify(tool, root):
    tools = root / "no-toolchain"
    tools.mkdir()
    env = {"PATH": str(tools), "LC_ALL": "C", "TZ": "UTC", "CARGO_NET_OFFLINE": "true"}
    if "SystemRoot" in os.environ:
        env["SystemRoot"] = os.environ["SystemRoot"]
    pairs = source_pairs()
    totals = {"commits": 0, "arithmetic_rollbacks": 0, "fuel_rollbacks": 0}
    for index, op in enumerate(OPS):
        cwd = root / str(index)
        cwd.mkdir()
        (cwd / "short.dur").write_bytes(
            f"int main(mut int value,int input){{value{op}=input;return value;}}".encode("ascii")
        )
        (cwd / "explicit.dur").write_bytes(
            f"int main(mut int value,int input){{value=value{op}(input);return value;}}".encode("ascii")
        )
        for form in ("short", "explicit"):
            if checked(tool, ["build-transaction", form + ".dur", form + ".durb"], cwd, env) != b"":
                raise ValueError(f"{op}: source was not compiled")
        if (cwd / "short.durb").read_bytes() != (cwd / "explicit.durb").read_bytes():
            raise ValueError(f"{op}: shorthand changed verified wire")
        initial = cwd / "state.d3s"
        args = cwd / "arg.d3s"
        output = cwd / "next.d3s"
        for left, right in pairs:
            trap, value = reference(op, left, right)
            initial.write_bytes(snapshot(left))
            args.write_bytes(snapshot(right))
            for fuel in (6,) if trap else (6, 5):
                raw = checked(tool, ["run-dur3-args-v1", "short.durb", initial, args, output,
                                     "--fuel", str(fuel)], cwd, env)
                receipt = json.loads(raw)
                if initial.read_bytes() != snapshot(left) or args.read_bytes() != snapshot(right):
                    raise ValueError("transaction modified an input snapshot")
                if trap or fuel == 5:
                    expected_trap = trap if trap else 1
                    pc, offset, used = (2, 18, 3) if trap else (5, 41, 5)
                    expected = {"profile": PROFILE, "outcome": "rolled_back",
                                "trap": expected_trap, "pc": pc, "offset": offset, "fuel_used": used}
                    if receipt != expected or output.exists():
                        raise ValueError(f"{left} {op} {right}, fuel={fuel}: {receipt!r} != {expected!r}")
                    totals["arithmetic_rollbacks" if trap else "fuel_rollbacks"] += 1
                else:
                    expected = {"profile": PROFILE, "outcome": "committed",
                                "value": str(value), "fuel_used": 6}
                    if receipt != expected or output.read_bytes() != snapshot(value):
                        raise ValueError(f"{left} {op} {right}: {receipt!r} != {expected!r}")
                    output.unlink()
                    totals["commits"] += 1
    return {"operand_pairs": len(pairs), "operators": len(OPS),
            "executions": sum(totals.values()), **totals}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dur", type=Path, required=True)
    opt = parser.parse_args()
    state = {"schema": 1, "seed": SEED, "stable_release_verified": False}
    try:
        with tempfile.TemporaryDirectory(prefix="dur215-compound-oracle-") as directory:
            result = verify(opt.dur.resolve(strict=True), Path(directory))
    except (OSError, ValueError, subprocess.SubprocessError) as err:
        print(json.dumps({**state, "passed": False, "error": str(err)}, sort_keys=True))
        return 2
    print(json.dumps({**state, "passed": True, **result}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
