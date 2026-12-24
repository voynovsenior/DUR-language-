#!/usr/bin/env python3
"""Compare previously supported routes, wire bytes, and replay using two real builds.

Both arguments are directories containing dur and dur-next; use binaries from
the unmodified 2.1.5-dev base for --reference, the Genesis tree for --candidate.
No state or binary is modified in either tree.
"""
import argparse
import json
from pathlib import Path
import subprocess
import tempfile

EXAMPLES = Path(__file__).resolve().parents[3] / "examples"


def snapshot(bin_dir, directory):
    checks = {}

    def record(tool, *args, accepted=True):
        p = subprocess.run([bin_dir / tool, *args], cwd=directory, capture_output=True, timeout=30)
        if (p.returncode == 0) != accepted:
            raise RuntimeError(f"Unexpected exit {p.returncode}: {tool} {args} {p.stderr!r}")
        checks[" ".join((tool, *args))] = (p.returncode, p.stdout, p.stderr)
        return p.stdout

    for tool in ("dur", "dur-next"):
        for cmd in ("--version", "--suite-version", "--protocol-json"):
            record(tool, cmd)
    for name in ("main.dur", "portable_flow.dur", "portable_loop.dur", "generic_records215.dur"):
        (directory / name).write_bytes((EXAMPLES / name).read_bytes())
    (directory / "contract.dur").write_bytes((EXAMPLES / "dur3_source214/contract.dur").read_bytes())
    (directory / "broken.dur").write_text("int main(){return false;}\n")
    record("dur-next", "check-json", "broken.dur", accepted=False)
    record("dur-next", "check", "generic_records215.dur")
    record("dur-next", "emit-rust", "generic_records215.dur")
    for mode, source in (("", "main.dur"), ("-flow", "portable_flow.dur"), ("-loop", "portable_loop.dur"), ("-transaction", "contract.dur")):
        record("dur", "check" + mode, source)
        record("dur", "build" + mode, source, source + "b")
        checks[f"wire/{source}"] = (directory / (source + "b")).read_bytes()
    record("dur", "run", "main.durb")
    record("dur", "run", "portable_flow.durb")
    record("dur", "run-dur2-v1", "portable_loop.durb")
    record("dur", "make-dur3-state", "input.d3s", "40", "2")
    record("dur", "run-dur3-v1", "contract.durb", "input.d3s", "committed.d3s", "--fuel", "6")
    record("dur", "inspect-dur3-state", "committed.d3s")
    receipt = record("dur", "run-dur3-v1", "contract.durb", "input.d3s", "aborted.d3s", "--fuel", "5")
    if b"rolled_back" not in receipt or (directory / "aborted.d3s").exists():
        raise ValueError("aborted transaction published output or returned unexpected receipt")
    for file in ("input.d3s", "committed.d3s"):
        checks["wire/" + file] = (directory / file).read_bytes()
    return checks


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("reference", "candidate"):
        p.add_argument("--" + name, required=True, type=Path)
    options = p.parse_args()
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        # One identical cwd is used for both runs; remove only our generated fixture
        # directory between runs, so absolute paths in diagnostics remain comparable.
        import shutil
        wd = root / "case"
        wd.mkdir()
        old = snapshot(options.reference.resolve(), wd)
        shutil.rmtree(wd)
        wd.mkdir()
        new = snapshot(options.candidate.resolve(), wd)
        failures = [k for k in old.keys() | new.keys() if old.get(k) != new.get(k)]
        print(json.dumps({"observations": len(old), "byte_mismatches": sorted(failures)}, sort_keys=True))
        raise SystemExit(bool(failures))
