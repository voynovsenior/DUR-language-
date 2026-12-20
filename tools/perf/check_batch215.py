#!/usr/bin/env python3
"""Compare bounded batch checks with exactly the same ordered observations."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import statistics
import subprocess
import tempfile
import time


def measure(before, after, root, rounds):
    empty = root / "no-toolchain"
    empty.mkdir()
    env = {k: v for k, v in os.environ.items() if k.upper() not in ("PATH", "CARGO", "RUSTC")}
    env["PATH"] = str(empty)
    provider = root / "shared.dur"
    # Each entry resolves and checks a common module but the clone cache is
    # allowed to reuse only the byte-identical unlinked syntax.
    provider.write_text("module shared;\n" + "\n".join(
        f"pub int helper{i}(){{return {i}+2;}}" for i in range(160)), encoding="utf-8")
    inputs = []
    for i in range(32):
        entry = root / f"case{i}.dur"
        body = f"module app scoped;import shared;int main(){{return shared.helper{i}();}}"
        if i in (0, 29):
            body = body.replace("int main(){return", "int main(){bool invalid=")
        entry.write_text(body, encoding="utf-8")
        inputs.append(entry)
    expected = None
    samples = [[], []]
    for i in range(rounds + 1):
        for slot in (range(2) if i % 2 == 0 else (1, 0)):
            compiler = (before, after)[slot]
            start = time.perf_counter_ns()
            checked = subprocess.run([compiler, "check-batch-json", *inputs], cwd=root,
                                     stdin=subprocess.DEVNULL, capture_output=True,
                                     timeout=20, check=False, env=env)
            elapsed = time.perf_counter_ns() - start
            if checked.returncode != 1 or checked.stderr or len(checked.stdout) > 65536:
                raise ValueError(f"{compiler}: batch failed with exit {checked.returncode}")
            if expected is None:
                rows = json.loads(checked.stdout)
                if (rows.get("ok") is not False or rows.get("schema") != 1
                        or len(rows.get("reports", [])) != len(inputs)
                        or [j for j, report in enumerate(rows["reports"]) if report["ok"] is False] != [0, 29]):
                    raise ValueError("the fixture did not produce the expected ordered diagnostics")
                expected = checked.stdout
            if checked.stdout != expected:
                raise ValueError(f"{compiler}: batch outputs are not byte-identical")
            if i:
                samples[slot].append(elapsed)
    return {
        "schema": 1,
        "workload": "32 local entries, one shared 160-function module, two source rejects",
        "samples_per_binary": rounds,
        "before_median_ms": round(statistics.median(samples[0]) / 1e6, 3),
        "after_median_ms": round(statistics.median(samples[1]) / 1e6, 3),
        "identical_output": True,
        "stable_performance_verified": False,
        "output_sha256": hashlib.sha256(expected).hexdigest(),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--before", type=Path, required=True)
    parser.add_argument("--after", type=Path, required=True)
    parser.add_argument("--rounds", type=int, default=9)
    args = parser.parse_args()
    if not 3 <= args.rounds <= 32:
        parser.error("rounds must be between 3 and 32")
    try:
        with tempfile.TemporaryDirectory(prefix="dur215-batch-syntax-") as work:
            result = measure(args.before.resolve(strict=True), args.after.resolve(strict=True),
                             Path(work), args.rounds)
        print(json.dumps(result, sort_keys=True))
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as err:
        parser.exit(1, f"batch syntax observation failed: {err}\n")


if __name__ == "__main__":
    main()
