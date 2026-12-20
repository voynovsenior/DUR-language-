#!/usr/bin/env python3
"""Compare unsaved project checks against the same revisions on disk."""
import argparse
from collections import Counter
import itertools
import json
import os
from pathlib import Path
import subprocess
import tempfile

import preflight214 as p


ENTRY = "main.dur"
ONE = "lib/one.dur"
TWO = "lib/two.dur"
BASE = {
    ENTRY: b"module app scoped;import lib.one;int main(){return lib.one.answer();}",
    ONE: b"module lib.one;pub int answer(){return 42;}",
    TWO: b"module lib.two;pub int answer(){return 21;}",
}


def cases():
    entries = [
        "import lib.one;int main(){return lib.one.answer();}",
        "import lib.one;int main(){return lib.one.answer(42);}",
        "import lib.one;int main(){return lib.one.answer(false);}",
        "import lib.two;int main(){return lib.two.answer();}",
        "import lib.one;import lib.two;int main(){return lib.one.answer()+lib.two.answer();}",
        "import lib.two;int main(){return lib.one.answer();}",
        "int main(){return (false);}",
        "int main(){return 42;}",
    ]
    one = [
        "pub int answer(){return 42;}",
        "pub int answer(int n){return n;}",
        "pub int answer(bool n){if(n){return 21;}return 42;}",
        "int answer(){return 21;}",
        "pub int answer(){return (false);}",
        "pub int answer(){return unknown();}",
        "pub int answer(){ return (",
    ]
    two = [
        "pub int answer(){return 21;}",
        "pub int answer(){return missing();}",
        "pub int answer(){return ('🦀');}",
    ]
    for e, first, second in itertools.product(entries, one, two):
        yield {
            ENTRY: ("module app scoped;\r\n/* café 🦀 */ " + e).encode(),
            ONE: ("module lib.one;\r\n/* π🙂 */ " + first).encode(),
            TWO: ("module lib.two;\r\n/* Ω */ " + second).encode(),
        }


def wire(buffers):
    return b"DUR-OVERLAY-1\n" + b"".join(
        name.encode() + b"\t" + str(len(data)).encode("ascii") + b"\n" + data
        for name, data in buffers
    )


def materialize(directory, revision):
    for name, data in revision.items():
        path = directory / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)


def report(compiler, cwd, payload, env):
    command = "check-json" if payload is None else "check-project-overlay-json"
    out = subprocess.run([compiler, command, ENTRY], cwd=cwd, input=payload, env=env,
                         capture_output=True, timeout=15)
    p.need(not out.stderr and 0 < len(out.stdout) <= 65_536 and out.returncode in (0, 1),
           "incorrect checker transport or status")
    result = p.parse(out.stdout)
    p.fields(result, ("ok", "diagnostic"), "overlay parity observation")
    p.need(result["ok"] is (out.returncode == 0)
           and (result["diagnostic"] is None if result["ok"] else type(result["diagnostic"]) is dict),
           "diagnostic response disagrees with exit")
    return out.returncode, out.stdout, result


def verify(compiler, root):
    original, control, empty = (root / name for name in ("saved", "materialized", "no-tools"))
    empty.mkdir()
    materialize(original, BASE)
    env = {**os.environ, "PATH": str(empty), "CARGO": str(empty / "cargo"),
           "RUSTC": str(empty / "rustc"), "CARGO_NET_OFFLINE": "true"}
    counts = Counter()
    for i, revision in enumerate(cases()):
        materialize(control, revision)
        reference = report(compiler, control, None, env)
        records = list(revision.items())
        if i % 2:
            records.reverse()
        records.append(("not-in-graph.dur", b"This buffer is not parsed."))
        overlay = report(compiler, original, wire(records), env)
        p.need(overlay[:2] == reference[:2], f"case {i}: check differs from saved revision")
        issue = overlay[2]["diagnostic"]
        counts[issue["stage"] if issue else "accepted"] += 1
        p.need(all((original / name).read_bytes() == data for name, data in BASE.items())
               and not (original / "not-in-graph.dur").exists(),
               "overlay modified the saved project")
    p.need(all(counts.get(k, 0) > 0 for k in ("accepted", "type", "load")),
           "fixtures must include accepted, load and type outcomes")
    return dict(sorted(counts.items()))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler", required=True, type=Path)
    opt = parser.parse_args()
    state = {"schema": 1, "stable_release_verified": False}
    try:
        with tempfile.TemporaryDirectory(prefix="dur215-project-overlay-oracle-") as directory:
            result = verify(opt.compiler.resolve(strict=True), Path(directory))
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as err:
        print(json.dumps({**state, "passed": False, "error": str(err)}, sort_keys=True))
        return 2
    print(json.dumps({**state, "passed": True, "cases": sum(result.values()), "outcomes": result}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
