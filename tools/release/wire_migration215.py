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
            outcome_receipt = call(binary, "run-dur3-v1", contract, initial, out)
            outcome = parse(outcome_receipt)
            need(outcome["profile"] == "dur3-transaction-v1" and outcome["outcome"] == "committed"
                 and outcome["value"] == 42 and out.read_bytes() == state(42, 2),
                 "DUR3 cross-build commit changed")
            rolled = root / f"rollback-{i}.d3s"
            rollback_receipt = call(binary, "run-dur3-v1", contract, initial, rolled, "--fuel", "1")
            failure = parse(rollback_receipt)
            need(failure["profile"] == "dur3-transaction-v1" and failure["outcome"] == "rolled_back"
                 and failure["trap"] == 1 and failure["fuel_used"] == 1 and not rolled.exists()
                 and initial.read_bytes() == state(40, 2), "DUR3 cross-build rollback changed")
        # Independently form the text and binary goldens. Only the candidate
        # understands D3T1; the published D3S1 from that import must work in both.
        text = root / "initial.d3t"
        text.write_bytes(b"D3T1\n2\n40\n2\n")
        imported = root / "imported.d3s"
        need(call(tools[1], "import-dur3-state-text", text, imported) == "OK"
             and imported.read_bytes() == state(40, 2), "D3T1 import changed canonical D3S1")
        receipts, failures, outputs = [], [], []
        for i, binary in enumerate(tools):
            out = root / f"converted-commit-{i}.d3s"
            bad = root / f"converted-rollback-{i}.d3s"
            receipts.append(call(binary, "run-dur3-v1", programs[0][2], imported, out))
            failures.append(call(binary, "run-dur3-v1", programs[0][2], imported, bad, "--fuel", "1"))
            need(not bad.exists() and out.read_bytes() == state(42, 2), "D3T1-derived replay changed state")
            outputs.append(out)
        need(receipts[0] == receipts[1] and receipts[0] == outcome_receipt
             and failures[0] == failures[1] and failures[0] == rollback_receipt
             and imported.read_bytes() == state(40, 2) and text.read_bytes() == b"D3T1\n2\n40\n2\n",
             "D3T1-derived replay changed commit, rollback, or caller snapshot")
        exported = root / "from-baseline.d3t"
        need(call(tools[1], "export-dur3-state-text", outputs[0], exported) == "OK"
             and exported.read_bytes() == b"D3T1\n2\n42\n2\n", "export of baseline D3S1 changed")
    return {"schema": 1, "suites": suites, "directions": ["previous-to-candidate", "candidate-to-previous"],
            "formats": ["DUR0", "DUR2", "DUR3", "D3S1"],
            "candidate_interchange": ["D3T1"], "stable_release_verified": False}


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
