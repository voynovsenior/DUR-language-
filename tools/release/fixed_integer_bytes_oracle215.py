#!/usr/bin/env python3
"""Compare ordinary eight-byte codecs with independent integer serialization."""
import argparse
import json
import os
from pathlib import Path
import random
import subprocess
import tempfile

SEED = 2150210
ORDERS = (("be", "big"), ("le", "little"))


def inputs(seed):
    rng = random.Random(seed)
    # Force high-bit/sign differences, byte-order-sensitive words, and both
    # extremes before generated words. Keep the fixture stable and bounded.
    words = [bytes.fromhex(hexword) for hexword in (
        "0000000000000000", "ffffffffffffffff", "8000000000000000",
        "0000000000000080", "7fffffffffffffff", "ffffffffffffff7f",
        "0123456789abcdef", "fedcba9876543210", "0100000000000000",
        "0000000000000001", "aaaaaaaaaaaaaaaa", "5555555555555555",
    )]
    words.extend(rng.getrandbits(64).to_bytes(8, "big") for _ in range(72))
    wrong_sizes = [bytes(rng.getrandbits(8) for _ in range(n)) for n in range(65) if n != 8]
    return words, wrong_sizes


def positive_cases(raws):
    lines = []
    for raw in raws:
        blob = raw.hex()
        for suffix, order in ORDERS:
            signed = int.from_bytes(raw, order, signed=True)
            unsigned = int.from_bytes(raw, order, signed=False)
            lines.extend((
                f'int s={signed};if(!text_eq(bytes_to_hex(i64_to_{suffix}(s)),"{blob}"))',
                f'uint64 u={unsigned};if(!text_eq(bytes_to_hex(u64_to_{suffix}(u)),"{blob}"))',
                f'Bytes b=bytes_from_hex("{blob}");if(i64_from_{suffix}(b)!={signed})',
                f'IntResult r=try_i64_from_{suffix}(bytes_from_hex("{blob}"));'
                f'if(int_result_code(r)!=0||int_result_or(r,0)!={signed})',
                f'uint64 expected={unsigned};match(try_u64_from_{suffix}(bytes_from_hex("{blob}")))'
                '{Option::None=>{FAIL},Option::Some(x)=>{if(x!=expected){FAIL}}}',
            ))
    return lines


def negative_cases(raws):
    lines = []
    for raw in raws:
        for suffix, _ in ORDERS:
            blob = raw.hex()
            lines.extend((
                f'Bytes b=bytes_from_hex("{blob}");if(int_result_code(try_i64_from_{suffix}(b))!=1)',
                f'match(try_u64_from_{suffix}(bytes_from_hex("{blob}")))'
                '{Option::None=>{},Option::Some(x)=>{FAIL}}',
            ))
    return lines


def check_programs(root, cases, first_observation):
    """Split to bound source, binding, fuel and hosted arena usage per binary."""
    for start in range(0, len(cases), 60):
        name = f"checks{first_observation + start:04}"
        rows = ["int main(){"]
        for index, pattern in enumerate(cases[start:start + 60], first_observation + start):
            fail = f"return -{index};"
            body = pattern.replace("FAIL", fail) if "FAIL" in pattern else f"{pattern}{{{fail}}}"
            rows.append("{" + body + "}")
        rows.append("return 42;}")
        path = root / (name + ".dur")
        path.write_text("\n".join(rows) + "\n", encoding="utf-8")
        yield path, 0, "42\n", ""


def trap_programs(root):
    for suffix, _ in ORDERS:
        for length in (0, 7, 9, 64):
            path = root / f"trap-{suffix}-{length}.dur"
            path.write_text(
                f'int main(){{return i64_from_{suffix}(bytes_from_hex("{"00" * length}"));}}',
                encoding="utf-8",
            )
            yield path, 1, "", f"DUR runtime error: i64_from_{suffix} requires exactly 8 bytes\n"


def verify(compiler, root, seed):
    words, lengths = inputs(seed)
    accepted, recoveries = positive_cases(words), negative_cases(lengths)
    traps = list(trap_programs(root))
    checks = [
        *check_programs(root, accepted, 1),
        *check_programs(root, recoveries, len(accepted) + 1),
        *traps,
    ]
    exe = ".exe" if os.name == "nt" else ""
    artifacts = [(source, source.with_suffix(exe), exit_code, stdout, stderr)
                 for source, exit_code, stdout, stderr in checks]
    env = dict(os.environ, CARGO_NET_OFFLINE="true")
    env.pop("DUR_STORAGE_ROOT", None)
    env.pop("DUR_NET_ADDR", None)
    args = [path for source, binary, *_ in artifacts for path in (source, binary)]
    built = subprocess.run([compiler, "build-batch", "--profile", "speed", *args],
                           cwd=root, env=env, encoding="utf-8", capture_output=True,
                           stdin=subprocess.DEVNULL, timeout=600)
    if built.returncode:
        raise ValueError(f"codec fixtures did not compile: {built.stderr[-1600:]!r}")
    for source, binary, code, stdout, stderr in artifacts:
        out = subprocess.run([binary], cwd=root, env=env, encoding="utf-8", capture_output=True,
                             stdin=subprocess.DEVNULL, timeout=20)
        if (out.returncode, out.stdout, out.stderr) != (code, stdout, stderr):
            raise ValueError(f"{source.name}: wrong codec output: "
                             f"{out.returncode}, {out.stdout[:200]!r}, {out.stderr[:350]!r}")
    return {"words": len(words), "invalid_widths": len(lengths), "exact_word_checks": len(accepted),
            "recovered_invalid_lengths": len(recoveries), "trapping_invalid_lengths": len(traps),
            "observations": len(accepted) + len(recoveries) + len(traps)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler", required=True, type=Path)
    parser.add_argument("--seed", type=int, default=SEED)
    opt = parser.parse_args()
    state = {"schema": 1, "stable_release_verified": False, "seed": opt.seed}
    try:
        with tempfile.TemporaryDirectory(prefix="dur215-i64-codec-") as work:
            observed = verify(opt.compiler.resolve(strict=True), Path(work), opt.seed)
    except (OSError, ValueError, subprocess.SubprocessError) as err:
        print(json.dumps({**state, "passed": False, "error": str(err)}, sort_keys=True))
        return 2
    print(json.dumps({**state, **observed, "passed": True}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
