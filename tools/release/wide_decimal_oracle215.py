#!/usr/bin/env python3
"""Compare ordinary wide decimal formatting and parsing with Python integers."""
import argparse
import json
import os
from pathlib import Path
import random
import re
import subprocess
import tempfile


SEED = 2150218
CHUNK = 48
TYPES = {
    "int128": (-(1 << 127), (1 << 127) - 1),
    "uint128": (0, (1 << 128) - 1),
    "uint256": (0, (1 << 256) - 1),
}
NONE = "!none"


def quoted(s):
    return '"' + "".join(c if " " <= c <= "~" and c not in '"\\'
                         else f"\\u{{{ord(c):x}}}" for c in s) + '"'


def parse_expected(kind, spelling):
    lo, hi = TYPES[kind]
    pattern = r"0|-?[1-9][0-9]*" if lo < 0 else r"0|[1-9][0-9]*"
    if re.fullmatch(pattern, spelling) is None:
        return NONE
    value = int(spelling)
    return str(value) if lo <= value <= hi else NONE


def cases():
    rng = random.Random(SEED)
    invalid = ["", "00", "-0", "+0", "+1", "-", "01", " 1", "1\n", "1\t", "1\0",
               "１", "١", "−1", "0x1", "0b1", "1.0", "1e1", "1_0", "9" * 100]
    for kind, (lo, hi) in TYPES.items():
        valid = sorted({lo, lo + 1, 0, 1, hi - 1, hi}
                       | {rng.randint(lo, hi) for _ in range(120)})
        for n in valid:
            yield kind, "format", str(n), str(n)
        probe = [*map(str, valid), str(lo - 1), str(hi + 1), *invalid]
        probe += [str(rng.randint(0, 9)) + str(rng.randint(0, hi)) for _ in range(18)]
        for spelling in probe:
            yield kind, "parse", spelling, parse_expected(kind, spelling)


def source(batch):
    declarations = []
    calls = []
    for kind in sorted({row[0] for row in batch}):
        declarations.append(f"""void output_{kind}({kind} n){{
    int written=print_text({kind}_to_decimal_text(n));
}}
void show_{kind}(Option<{kind}> value){{
    match(value){{
        Option::Some(n)=>{{output_{kind}(n);}},
        Option::None=>{{int written=print_text("!none");}}
    }}
}}
""")
    for number, (kind, operation, value, _) in enumerate(batch):
        if operation == "parse":
            calls.append(f"show_{kind}(try_decimal_text_to_{kind}({quoted(value)}));")
        else:
            calls.append(f"{kind} value_{number}={value};output_{kind}(value_{number});")
    return "".join(declarations) + "int main(){\n" + "\n".join(calls) + "\nreturn 0;\n}\n"


def verify(compiler, cwd):
    rows = list(cases())
    programs, expected = [], []
    for start in range(0, len(rows), CHUNK):
        batch = rows[start:start + CHUNK]
        script = cwd / f"wide{len(programs)}.dur"
        script.write_text(source(batch), encoding="utf-8")
        programs.append(script)
        expected.extend([*(row[3] for row in batch), "0"])
    env = {**os.environ, "CARGO_NET_OFFLINE": "true"}
    result = subprocess.run([compiler, "run-batch", "--profile", "speed", *programs],
                            cwd=cwd, env=env, encoding="utf-8", capture_output=True,
                            stdin=subprocess.DEVNULL, timeout=360)
    if result.returncode or result.stderr:
        raise ValueError(f"native comparison failed: {result.stderr[-1800:]}")
    actual = result.stdout.splitlines()
    if actual != expected:
        first = next((i for i, (a, b) in enumerate(zip(actual, expected)) if a != b),
                     min(len(actual), len(expected)))
        raise ValueError(f"observation {first}: saw {actual[first:first+1]}, expected {expected[first:first+1]}")
    return {"observations": len(rows),
            "formatted": sum(operation == "format" for _, operation, _, _ in rows),
            "invalid": sum(value == NONE for _, _, _, value in rows)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler", required=True, type=Path)
    opt = parser.parse_args()
    state = {"schema": 1, "seed": SEED, "stable_release_verified": False}
    try:
        with tempfile.TemporaryDirectory(prefix="dur215-wide-decimal-") as directory:
            result = verify(opt.compiler.resolve(strict=True), Path(directory))
    except (OSError, ValueError, subprocess.SubprocessError) as err:
        print(json.dumps({**state, "passed": False, "error": str(err)}, sort_keys=True))
        return 2
    print(json.dumps({**state, "passed": True, **result}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
