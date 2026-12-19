#!/usr/bin/env python3
"""Measure equivalent scalar native builds on one declared development host."""
import argparse
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import tempfile
import time

from bench import measurement

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "release"))
from scalar_oracle215 import source, vectors  # noqa: E402


def timed(command, cwd, env):
    start = time.perf_counter_ns()
    run = subprocess.run(command, cwd=cwd, env=env, encoding="utf-8", capture_output=True,
                         check=False, timeout=90)
    elapsed = (time.perf_counter_ns() - start) / 1e6
    if run.returncode or run.stderr:
        raise ValueError(f"{command[1:3]!r}: status={run.returncode}, stderr={run.stderr[:700]!r}")
    return elapsed, run.stdout


def run(compiler, cwd, samples, count, direct):
    env = dict(os.environ, CARGO_NET_OFFLINE="true")
    env.pop("DUR_NET_ADDR", None)
    env.pop("DUR_STORAGE_ROOT", None)
    _, version = timed([compiler, "--version"], cwd, env)
    if version.strip() != "DUR Next 2.1.5-dev":
        raise ValueError("unexpected compiler version")
    fixture = cwd / "numeric.dur"
    fixture.write_text(source(vectors(215, count, True), False), encoding="utf-8")
    measured = {}
    commands = [
        ("rust-verified-speed", ["build-deterministic", "--profile", "speed"]),
        ("system-c11", ["build-direct-c11"]),
    ]
    if direct:
        commands.append(("linux-x64-assembly", ["build-direct"]))
    for label, _ in commands:
        measured[label] = {"build_elapsed_ms": [], "run_elapsed_ms": [], "binary_bytes": []}
    expected = f"{count}\n"
    suffix = ".exe" if os.name == "nt" else ""
    for i in range(-1, samples):
        rotation = i % len(commands)
        for label, command in (commands[rotation:] + commands[:rotation]):
            executable = cwd / f"{label}_{i}{suffix}"
            build_elapsed, built = timed([compiler, *command, fixture, executable], cwd, env)
            if built or not executable.is_file():
                raise ValueError(f"{label} did not create its own native executable")
            run_elapsed, output = timed([executable], cwd, env)
            if output != expected:
                raise ValueError(f"{label} produced {output[:300]!r}, expected {expected!r}")
            if i >= 0:
                row = measured[label]
                row["build_elapsed_ms"].append(build_elapsed)
                row["run_elapsed_ms"].append(run_elapsed)
                row["binary_bytes"].append(executable.stat().st_size)
            executable.unlink()
    return {
        "schema": "dur-direct-backends-observation/1",
        "platform": platform.platform(),
        "collated_matches": samples * count * len(commands),
        "compiler_version": version.strip(),
        "cases": count,
        "samples": samples,
        "stable_release_verified": False,
        "by_backend": {
            label: {
                "build_elapsed_ms": measurement(metrics["build_elapsed_ms"]),
                "run_elapsed_ms": measurement(metrics["run_elapsed_ms"]),
                "binary_bytes": metrics["binary_bytes"],
            }
            for label, metrics in measured.items()
        },
    }


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--compiler", type=Path, required=True)
    cli.add_argument("--samples", type=int, default=20)
    cli.add_argument("--cases", type=int, default=192)
    cli.add_argument("--direct", action="store_true", help="also measure direct GNU/Linux x86-64")
    options = cli.parse_args()
    if not (3 <= options.samples <= 41 and 32 <= options.cases <= 256):
        cli.error("samples must be 3..41 and cases 32..256")
    try:
        with tempfile.TemporaryDirectory(prefix="dur-215-direct-perf-") as tmp:
            report = run(options.compiler.resolve(strict=True), Path(tmp),
                         options.samples, options.cases, options.direct)
        print(json.dumps(report, sort_keys=True))
    except (OSError, ValueError, subprocess.SubprocessError) as err:
        print(json.dumps({"error": str(err), "stable_release_verified": False}, sort_keys=True))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
