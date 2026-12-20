#!/usr/bin/env python3
"""Compare typed indexed assignment to the independent ordinary integer model."""
import argparse
import json
import os
from pathlib import Path
import random
import subprocess
import tempfile

from integer_width_oracle215 import WIDTHS, vectors


def files(root, seed):
    rng = random.Random(seed)
    programs, descriptions = [], []
    for signed, bits in WIDTHS:
        width = ("int" if signed else "uint") + str(bits)
        lines = ["int main(){"]
        for operation in vectors(signed, bits, rng):
            a, b, op, expected = (operation.left, operation.right,
                                  operation.operator, operation.value)
            checks = len(descriptions) + 1
            descriptions.extend([(width, "set", operation), (width, "compound", operation)])
            lines.append(f"{{mut {width}[2] v=[({a}),1];{width} expected={expected};"
                         f"{width} sentinel=1; v[0]=({a}){op}({b});"
                         f"if(v[0]!=expected||v[1]!=sentinel){{return -{checks};}}"
                         f"v[0]=({a}); v[0]{op}=({b});"
                         f"if(v[0]!=expected||v[1]!=sentinel){{return -{checks + 1};}}}}")
        lines.append("return 42;}")
        entry = root / f"{width}.dur"
        entry.write_text("\n".join(lines) + "\n", encoding="utf-8")
        programs.append(entry)
    return programs, descriptions


def verify(compiler, cwd, seed):
    env = dict(os.environ, CARGO_NET_OFFLINE="true")
    env.pop("DUR_NET_ADDR", None)
    env.pop("DUR_STORAGE_ROOT", None)
    inputs, observations = files(cwd, seed)
    out = subprocess.run([compiler, "run-batch", "--profile", "speed", *inputs],
                         cwd=cwd, env=env, encoding="utf-8", capture_output=True,
                         check=False, stdin=subprocess.DEVNULL, timeout=360)
    if out.returncode or out.stderr or out.stdout != "42\n" * len(inputs):
        failure = next((observations[-int(line) - 1] for line in out.stdout.splitlines()
                        if line.startswith("-") and line[1:].isdigit()
                        and 0 < -int(line) <= len(observations)), None)
        raise ValueError(f"indexed assignment changed width, value, or sibling: {failure!r}; "
                         f"stdout={out.stdout[:350]!r} stderr={out.stderr[-1200:]!r}")
    return len(inputs), len(observations)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler", required=True, type=Path)
    parser.add_argument("--seed", type=int, default=735)
    opt = parser.parse_args()
    state = {"schema": 1, "stable_release_verified": False, "seed": opt.seed}
    try:
        with tempfile.TemporaryDirectory(prefix="dur215-indexed-oracle-") as directory:
            widths, samples = verify(opt.compiler.resolve(strict=True), Path(directory), opt.seed)
    except (OSError, ValueError, subprocess.SubprocessError) as err:
        print(json.dumps({**state, "passed": False, "error": str(err)}, sort_keys=True))
        return 2
    print(json.dumps({**state, "passed": True, "widths": widths, "observations": samples}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
