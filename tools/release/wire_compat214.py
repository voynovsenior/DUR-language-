#!/usr/bin/env python3
"""Compare a trusted baseline dur and a candidate using their public CLIs only."""
import argparse
import json
from pathlib import Path
import subprocess
import tempfile


def invoke(tool, *args, want=0):
    p = subprocess.run([tool, *args], capture_output=True, timeout=15)
    if p.returncode != want or (want == 0 and p.stderr) or (want != 0 and p.stdout):
        raise ValueError(f"{tool.name} {args} exited {p.returncode}: {p.stdout!r} {p.stderr!r}")
    return p.stdout.strip()


def check(baseline, candidate, examples):
    for i, (cmd, name, value) in enumerate((
        ("build", "legacy_scalar214", b"42"),
        ("build-flow", "portable_flow", b"40"),
        ("build-loop", "portable_loop", b"42"),
    )):
        with tempfile.TemporaryDirectory(prefix="dur-wire-compat-") as tmp:
            outputs = []
            for n, tool in enumerate((baseline, candidate)):
                out = Path(tmp) / f"{n}.durb"
                invoke(tool, cmd, examples / (name + ".dur"), out)
                outputs.append(out)
            wire = outputs[0].read_bytes()
            if wire[:4] != f"DUR{i}".encode() or wire != outputs[1].read_bytes():
                raise ValueError(f"DUR{i} emitted bytes differ")
            old_trap = None
            for tool in (baseline, candidate):
                for out in outputs:
                    if invoke(tool, "verify", out) != b"OK" or invoke(tool, "run", out) != value:
                        raise ValueError(f"DUR{i} execution differs")
                    if i == 2:
                        ok = json.loads(invoke(tool, "run-dur2-v1", out, "--fuel", "239"))
                        trap = json.loads(invoke(tool, "run-dur2-v1", out, "--fuel", "238"))
                        if ok != {"profile": "dur2-integer-v1", "outcome": "returned", "value": 42, "fuel_used": 239}:
                            raise ValueError(f"unexpected success receipt: {ok!r}")
                        if (trap.get("profile"), trap.get("outcome"), trap.get("trap"), trap.get("fuel_used")) != (
                                "dur2-integer-v1", "trapped", 1, 238) or (old_trap is not None and old_trap != trap):
                            raise ValueError(f"unexpected trap receipt: {trap!r}")
                        old_trap = trap
                        invoke(tool, "run", out, "--fuel", "238", want=1)
        print(f"DUR{i}: byte-identical; both tools verified and ran both artifacts")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("baseline", "candidate", "examples"):
        parser.add_argument(name, type=lambda s: Path(s).resolve())
    args = parser.parse_args()
    check(args.baseline, args.candidate, args.examples)


if __name__ == "__main__":
    main()
