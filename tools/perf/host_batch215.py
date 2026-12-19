#!/usr/bin/env python3
"""Measure serial standalone and one private batch on two fixed host programs."""
import argparse
import json
import os
from pathlib import Path
import platform
import statistics
import subprocess
import tempfile
import time


def measure(compiler, first, second, folder, batch, env):
    suffix = ".exe" if os.name == "nt" else ""
    outputs = [folder / ("first" + suffix), folder / ("second" + suffix)]
    commands = (
        [[compiler, "build-batch", first, outputs[0], second, outputs[1]]]
        if batch
        else [[compiler, "build", source, output]
              for source, output in zip((first, second), outputs, strict=True)]
    )
    start = time.perf_counter()
    for command in commands:
        subprocess.run(command, cwd=folder, env=env, check=True, timeout=300,
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    elapsed = time.perf_counter() - start
    for output, value in zip(outputs, ("42", "7"), strict=True):
        observed = subprocess.run([output], cwd=folder, env=env, check=True, timeout=15,
                                  capture_output=True, text=True)
        if observed.stdout.strip() != value or observed.stderr:
            raise ValueError(f"{output.name}: wrong runtime result")
    return elapsed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler", type=Path, required=True)
    parser.add_argument("--trials", type=int, choices=range(1, 6), default=1)
    args = parser.parse_args()
    compiler = args.compiler.resolve(strict=True)
    env = {**os.environ, "CARGO_NET_OFFLINE": "true"}
    for forbidden in ("DUR_STORAGE_ROOT", "DUR_NET_ADDR", "GH_TOKEN", "GITHUB_TOKEN"):
        env.pop(forbidden, None)
    data = {"standalone_seconds": [], "batch_seconds": []}
    with tempfile.TemporaryDirectory(prefix="dur-host-batch215-") as root:
        work = Path(root)
        first = work / "first.dur"
        second = work / "second.dur"
        first.write_text('int main(){return text_scalar_count("é")+41;}\n', encoding="utf-8")
        second.write_text('int main(){return text_len("🙂")+3;}\n', encoding="utf-8")
        for trial in range(args.trials):
            for batch in ((False, True) if trial % 2 == 0 else (True, False)):
                key = "batch_seconds" if batch else "standalone_seconds"
                target = work / f"{key}-{trial}"
                target.mkdir()
                data[key].append(measure(compiler, first, second, target, batch, env))
    ratio = statistics.median(data["standalone_seconds"]) / statistics.median(data["batch_seconds"])
    print(json.dumps({"system": platform.system(), "machine": platform.machine(),
                      "trials": args.trials, "speedup_median": round(ratio, 3),
                      "stable_release_verified": False,
                      **{k: [round(v, 3) for v in rows] for k, rows in data.items()}},
                     sort_keys=True))


if __name__ == "__main__":
    main()
