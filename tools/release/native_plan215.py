#!/usr/bin/env python3
"""Exercise actual native renderer boundaries without emitting or building code."""
import argparse
import json
import os
import re
from pathlib import Path
import subprocess
import tempfile

import preflight214 as p
import stable_spec215 as spec


FIXTURE_PATH = "docs/specification/DUR-2.1.5-native-plan-observations.json"
FAMILIES = {
    "array": "DUR-ARRAY-PROJECTION",
    "record": "DUR-RECORD-BUDGET",
}
RECORD_FIELDS = 32


def fixtures(raw, known_rules):
    data = p.parse(raw)
    p.fields(data, ("schema", "complete", "cases"), "renderer boundaries")
    p.need(data["schema"] == "dur-2.1.5-native-plan-observations/1" and data["complete"] is False
           and type(data["cases"]) is list and len(data["cases"]) == len(FAMILIES),
           "expected partial renderer boundary observations")
    seen_ids, seen_families = set(), set()
    for row in data["cases"]:
        p.fields(row, ("id", "fixture", "draft_rule"), "renderer boundary fixture")
        identity, family, rule = row["id"], row["fixture"], row["draft_rule"]
        p.need(type(identity) is str and re.fullmatch(r"[a-z][a-z0-9-]{0,63}", identity) and identity not in seen_ids,
               "invalid or repeated renderer observation ID")
        p.need(type(family) is str and family in FAMILIES and family not in seen_families,
               "unknown or repeated renderer boundary family")
        p.need(type(rule) is str and rule == FAMILIES[family] and rule in known_rules,
               f"{identity}: renderer observation must link its tracked draft rule")
        seen_ids.add(identity)
        seen_families.add(family)
    return data["cases"]


def source(family):
    if family == "array":
        # Match the runtime witnesses: seven 64-cell reads plus the single
        # 64-cell array parameter = 512. Add an otherwise unused one-cell
        # array parameter for 513; the expression and dynamic index stay equal.
        exact = "+".join(["a[i]"] + ["a[0]"] * 6)
        return (f"int edge(int[64] a,int i){{return {exact};}}\n"
                f"int over(int[64] a,int i,int[1] spare){{return {exact};}}\n"
                "int main(){return 42;}\n")

    # Two 32-cell parameter slots and seven pairs of 32-cell materialized
    # parent and child reads; the additional one-cell parameter gives 513.
    fields = "".join(f"int f{i};" for i in range(RECORD_FIELDS))
    expression = "+".join(["v.child.f0"] * 7)
    if family == "record":
        return (f"struct Leaf{{{fields}}}\n"
                "struct Outer{Leaf child;}struct One{int leaf;}\n"
                f"int edge(Outer v,Leaf spare){{return {expression};}}\n"
                f"int over(Outer v,Leaf spare,One extra){{return {expression};}}\n"
                "int main(){return 42;}\n")
    raise ValueError(f"unknown renderer fixture family: {family}")


def expected_plan():
    return {
        "schema": 1,
        "report": {"ok": True, "diagnostic": None},
        "functions": [
            {"name": "edge", "lowering": "verified-ir", "reason": None},
            {"name": "over", "lowering": "checked-ast", "reason": "aggregate-projection-limit"},
            {"name": "main", "lowering": "verified-ir", "reason": None},
        ],
    }


def run(compiler, rows, directory):
    no_tools = directory / "empty-path"
    no_tools.mkdir()
    env = {**os.environ, "PATH": str(no_tools), "CARGO": str(no_tools / "cargo"),
           "RUSTC": str(no_tools / "rustc"), "CARGO_NET_OFFLINE": "true"}
    observations = []
    for row in rows:
        folder = directory / row["id"]
        folder.mkdir()
        (folder / "main.dur").write_bytes(source(row["fixture"]).encode("utf-8"))
        (folder / "dur.project").write_bytes(b"name = p\nversion = 1.0.0\nentry = main.dur\n")
        for entry, args in (
            ("source", ["plan-native-json", "main.dur"]),
            ("package", ["package", "plan-native-json", "."]),
        ):
            process = subprocess.run([compiler, *args], cwd=folder, env=env,
                                     stdin=subprocess.DEVNULL, capture_output=True, timeout=15)
            p.need(process.returncode == 0 and not process.stderr and len(process.stdout) < 4096,
                   f"{row['id']} ({entry}): renderer returned an error")
            plan = p.parse(process.stdout)
            p.need(type(plan) is dict and type(plan.get("schema")) is int
                   and plan == expected_plan() and plan["report"]["ok"] is True,
                   f"{row['id']} ({entry}): incorrect ordinary renderer decisions: {plan!r}")
            observations.append({"id": row["id"], "draft_rule": row["draft_rule"], "entry": entry,
                                 "edge": "verified-ir", "over": "checked-ast",
                                 "over_reason": "aggregate-projection-limit"})
    return observations


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler", required=True, type=Path)
    opt = parser.parse_args()
    state = {"schema": 1, "complete": False, "publish_allowed": False}
    try:
        cases = fixtures((spec.ROOT / FIXTURE_PATH).read_bytes(), set(FAMILIES.values()))
        with tempfile.TemporaryDirectory(prefix="dur215-plan-") as directory:
            result = run(opt.compiler.resolve(strict=True), cases, Path(directory))
    except (*spec.ERRORS, subprocess.SubprocessError) as error:
        print(json.dumps({**state, "passed": False, "error": str(error)}, sort_keys=True))
        return 2
    print(json.dumps({**state, "passed": True, "observations": result}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
