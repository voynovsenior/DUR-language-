#!/usr/bin/env python3
"""Verify the explicitly partial DUR 2.1.5 named ownership draft."""
import argparse
import json
import os
from pathlib import Path
import re
import sys
import tempfile

import preflight214 as p
import stable_spec215 as spec

DOC = spec.ROOT / "docs" / "specification" / "DUR-2.1.5-named-ownership.md"
CASES = DOC.with_name("DUR-2.1.5-named-ownership-cases.json")
PROFILE = "named-ownership-draft"


def tranche(doc, definition):
    p.fields(doc, ("schema", "candidate", "complete", "rules", "cases", "conflict_ranges"), PROFILE)
    p.need(doc["schema"] == PROFILE and doc["candidate"] == spec.VERSION and doc["complete"] is False,
           "expected an explicitly partial named ownership tranche")
    rules = doc["rules"]
    ids = re.findall(r"^### `(DUR-OWN-[A-Z-]+)`\r?$", definition, re.M)
    p.need(type(rules) is dict and ids and len(ids) == len(set(ids)) and set(ids) == rules.keys(),
           "rule IDs must match their exact definitions")
    pairs = spec.operations_for({"schema": 1, "version": spec.VERSION, "rules": rules})
    cases = spec.validate_fixture_cases({"schema": 1, "version": spec.VERSION, "cases": doc["cases"]}, pairs)
    refs = {c["id"]: c for c in cases}
    ranges = doc["conflict_ranges"]
    p.need(type(ranges) is dict and ranges, "requires independent position vectors")
    for ident, pair in ranges.items():
        p.need(ident in refs, "position vector refers to an unknown case")
        case = refs[ident]
        p.need(case["operation"] == "check-reject" and case["expected"]["stage"] == "ownership"
               and "DUR-O002:" in case["expected"]["message"], "expected ownership conflict for position vector")
        p.fields(pair, ("primary", "related"), "paired ranges")
        for span in pair.values():
            p.fields(span, ("file", "start", "end"), "expected source range")
            p.need(span["file"] in case["files"] and type(span["start"]) is int and type(span["end"]) is int
                   and 0 <= span["start"] < span["end"] <= len(spec.contents(case["files"][span["file"]])),
                   "invalid expected source offsets")
    return cases, ranges


def verify_ranges(tool, case, work, env, empty, wanted):
    clean = {**env, "PATH": str(empty), "CARGO": str(empty / "cargo"), "RUSTC": str(empty / "rustc")}
    observed = spec.run(spec.case_command(tool, case, "check-json"), work, clean)
    diagnostic = p.parse(observed.stdout)["diagnostic"]
    p.need(observed.returncode == 1 and not observed.stderr
           and diagnostic.get("code") == "DUR-E-OWNERSHIP"
           and diagnostic.get("message") == case["expected"]["message"]
           and all(diagnostic.get(k) == v for k, v in wanted.items()),
           "primary/related source ranges did not match the independent vector")


def execute(tool, cases, ranges):
    with tempfile.TemporaryDirectory(prefix="dur215-named-ownership-") as name:
        root = Path(name)
        empty = root / "no-toolchain"
        empty.mkdir()
        env = {**os.environ, "LC_ALL": "C.UTF-8", "CARGO_NET_OFFLINE": "true"}
        for k in ("DUR_STORAGE_ROOT", "DUR_NET_ADDR", "GH_TOKEN", "GITHUB_TOKEN"):
            env.pop(k, None)
        version = spec.run([tool, "--version"], root, env)
        p.need(version.returncode == 0 and not version.stderr and version.stdout in
               ((spec.CLI_VERSION + "\n").encode(), (spec.CLI_VERSION + "-dev\n").encode()),
               "expected a DUR Next 2.1.5 development or stable compiler")
        results = []
        for case in cases:
            ident = case["id"]
            row = {k: case[k] for k in ("id", "rule", "operation")}
            row["passed"] = False
            try:
                work = root / ident
                spec.run_case(tool, case, work, env, empty)
                if ident in ranges:
                    verify_ranges(tool, case, work, env, empty, ranges[ident])
                    row["paired_ranges"] = True
                row["passed"] = True
            except spec.ERRORS as err:
                row["error"] = str(err)[:300]
            results.append(row)
        return {"compiler": version.stdout.decode().strip(), "results": results, "cases": len(results),
                "passed": all(r["passed"] for r in results)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler", type=Path, required=True)
    opt = parser.parse_args()
    state = {"profile": PROFILE, "complete": False, "publish_allowed": False}
    try:
        cases, ranges = tranche(p.parse(p.read(CASES, p.MAX_JSON)), p.read(DOC, p.MAX_JSON).decode("utf-8"))
        result = execute(opt.compiler.resolve(strict=True), cases, ranges)
        print(json.dumps({**state, **result}, sort_keys=True))
        return 0 if result["passed"] else 1
    except spec.ERRORS as err:
        print(json.dumps({**state, "passed": False, "error": str(err)}, sort_keys=True))
        return 2


if __name__ == "__main__":
    sys.exit(main())
