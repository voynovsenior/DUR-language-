#!/usr/bin/env python3
"""Exercise bidirectional DUR0/DUR2/DUR3 interchange between two real builds."""
import argparse
import json
import os
from pathlib import Path
import struct
import subprocess
import tempfile

from protocol215 import run
from spec_matrix import need, parse


def state(balance, delta):
    return struct.pack("<4sIqq", b"D3S1", 2, balance, delta)


def verify(previous, candidate):
    tools = tuple(p.resolve(strict=True) for p in (previous, candidate))
    need(tools[0] != tools[1], "supply two separately built executables")
    examples = Path(__file__).resolve().parents[2] / "examples"
    env = {k: v for k, v in os.environ.items() if k.upper() not in {
        "PATH", "CARGO", "RUSTC", "RUSTUP_HOME", "CARGO_HOME",
        "DUR_STORAGE_ROOT", "DUR_NET_ADDR",
    }}
    with tempfile.TemporaryDirectory(prefix="dur215-wire-migration-") as tmp:
        root = Path(tmp)
        empty = root / "empty path"
        empty.mkdir()
        env["PATH"] = str(empty)

        def call(binary, *args):
            return run(binary, list(args), root, env)

        suites = [call(binary, "--suite-version") for binary in tools]
        states, programs = [], []
        for i, binary in enumerate(tools):
            files = [root / f"{i}-{version}.durb" for version in (0, 2, 3)]
            for command, source, output in zip(
                ("build", "build-loop", "build-transaction"),
                ("legacy_scalar214.dur", "portable_loop.dur", "dur3_source214/contract.dur"),
                files,
                strict=True,
            ):
                need(call(binary, command, examples / source, output) == "",
                     f"unexpected output from {command}")
            initial = root / f"{i}.d3s"
            need(call(binary, "make-dur3-state", initial, "40", "2") == "OK"
                 and initial.read_bytes() == state(40, 2), "state encoding changed")
            programs.append(files)
            states.append(initial)

        for i, binary in enumerate(tools):
            plain, loop, contract = programs[1 - i]
            initial = states[1 - i]
            need(call(binary, "verify", plain) == "OK" and call(binary, "run", plain) == "42",
                 "DUR0 cross-build replay changed")
            need(parse(call(binary, "run-dur2-v1", loop, "--fuel", "239")) == {
                "profile": "dur2-integer-v1", "outcome": "returned", "value": 42, "fuel_used": 239,
            }, "DUR2 cross-build result or fuel changed")
            need(parse(call(binary, "inspect-dur3-state", initial)) == {
                "profile": "dur3-transaction-v1", "slots": ["40", "2"],
            }, "DUR3 cross-build inspect changed")
            out = root / f"committed-{i}.d3s"
            outcome = parse(call(binary, "run-dur3-v1", contract, initial, out))
            need(outcome["profile"] == "dur3-transaction-v1" and outcome["outcome"] == "committed"
                 and outcome["value"] == 42 and out.read_bytes() == state(42, 2),
                 "DUR3 cross-build commit changed")
            rolled = root / f"rollback-{i}.d3s"
            failure = parse(call(binary, "run-dur3-v1", contract, initial, rolled, "--fuel", "1"))
            need(failure["profile"] == "dur3-transaction-v1" and failure["outcome"] == "rolled_back"
                 and failure["trap"] == 1 and failure["fuel_used"] == 1 and not rolled.exists()
                 and initial.read_bytes() == state(40, 2), "DUR3 cross-build rollback changed")
    return {"schema": 1, "suites": suites, "directions": ["previous-to-candidate", "candidate-to-previous"],
            "formats": ["DUR0", "DUR2", "DUR3", "D3S1"], "stable_release_verified": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--previous", required=True, type=Path)
    parser.add_argument("--candidate", required=True, type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(verify(args.previous, args.candidate), sort_keys=True))
    except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError) as err:
        parser.exit(1, f"wire migration failed: {err}\n")


if __name__ == "__main__":
    main()
