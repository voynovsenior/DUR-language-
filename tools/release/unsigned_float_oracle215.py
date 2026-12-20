#!/usr/bin/env python3
"""Compare unsigned64 conversions to independent binary precision arithmetic."""
import argparse
import json
import os
from pathlib import Path
import random
import subprocess
import tempfile

LIMIT = 1 << 64


def integer_samples():
    points = {0, 1, LIMIT - 1}
    for power in range(1, 64):
        center = 1 << power
        points.update((center - 1, center, center + 1))
    rng = random.Random(215)
    for _ in range(48):
        points.add(rng.randrange(LIMIT))
        points.add(rng.randrange(1 << 12) << rng.randrange(52))
    return sorted(points)


def exactly_representable(value, precision):
    discard = max(0, value.bit_length() - precision)
    return value % (1 << discard) == 0


def source_files(root):
    paths, observations = [], []
    for kind, bits in (("float32", 24), ("float64", 53)):
        samples = integer_samples()
        # Separate source files keep each program within the frontend's token bounds.
        for start in range(0, len(samples), 36):
            lines = ["int main(){"]
            for value in samples[start:start + 36]:
                expect = exactly_representable(value, bits)
                observations.append((kind, value, expect))
                fail = -len(observations)
                lines.append(f"{{uint64 input={value};")
                if expect:
                    lines.append(f"{kind} expected={value}.0;match(cast<{kind}>(input)){{"
                                 f"Result::Ok(v)=>{{if(v!=expected){{return {fail};}}}},"
                                 f"Result::Err(_)=>{{return {fail};}}}}")
                else:
                    lines.append(f"match(cast<{kind}>(input)){{Result::Ok(_)=>{{return {fail};}},"
                                 f"Result::Err(e)=>{{if(e!=CastError::OutOfRange){{return {fail};}}}}}}")
                lines.append("}")
            lines.append("return 42;}")
            target = root / f"{kind}-{start}.dur"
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
        raise ValueError(f"unsigned floating cast mismatch: {failure!r}; "
                         f"stdout={out.stdout[:350]!r} stderr={out.stderr[-1600:]!r}")
    return len(observations), sum(expect for _, _, expect in observations)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler", required=True, type=Path)
    opt = parser.parse_args()
    state = {"schema": 1, "stable_release_verified": False}
    try:
        with tempfile.TemporaryDirectory(prefix="dur215-unsigned-float-") as directory:
            count, exact = verify(opt.compiler.resolve(strict=True), Path(directory))
    except (OSError, ValueError, subprocess.SubprocessError) as err:
        print(json.dumps({**state, "passed": False, "error": str(err)}, sort_keys=True))
        return 2
    print(json.dumps({**state, "passed": True, "observations": count,
                      "exact_values": exact, "rejected_rounding": count - exact}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
