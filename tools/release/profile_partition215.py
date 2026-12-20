#!/usr/bin/env python3
"""Compare ordinary and deterministic source admission without building code."""

import argparse
import json
import os
from pathlib import Path
import re
import tempfile

import preflight214 as p
import spec_matrix as checker
import stable_spec215 as spec

FIXTURE_PATH = "docs/specification/DUR-2.1.5-profile-partition-observations.json"
FIXTURE = spec.ROOT / FIXTURE_PATH


def fixtures(raw):
    doc = p.parse(raw)
    p.fields(doc, ("schema", "complete", "cases"), "profile partition")
    p.need(doc["schema"] == "dur-2.1.5-profile-partition/1" and doc["complete"] is False
           and type(doc["cases"]) is list and 1 <= len(doc["cases"]) <= 64,
           "expected a bounded partial profile partition")
    unique = set()
    for row in doc["cases"]:
        keys = ("id", "entry", "files", "profile_rejection")
        if type(row) is dict and "draft_rule" in row:
            keys += ("draft_rule",)
        if type(row) is dict and "admission_rule" in row:
            keys += ("admission_rule",)
        p.fields(row, keys, "profile observation")
        name, why = row["id"], row["profile_rejection"]
        p.need(type(name) is str and bool(re.fullmatch(r"[a-z0-9][a-z0-9-]{0,62}", name))
               and name not in unique
               and (why is None or type(why) is str and why.startswith("deterministic profile: ")
                    and len(why) <= 300), "invalid case id or deterministic diagnostic")
        if "draft_rule" in row:
            rule = row["draft_rule"]
            p.need(why is not None and type(rule) is str
                   and re.fullmatch(r"DUR-[A-Z]+(?:-[A-Z]+)+", rule) is not None,
                   f"{name}: a draft rule link needs a specific profile rejection")
        if "admission_rule" in row:
            rule = row["admission_rule"]
            p.need(why is None and type(rule) is str
                   and re.fullmatch(r"DUR-[A-Z]+(?:-[A-Z]+)+", rule) is not None,
                   f"{name}: an admission rule link requires deterministic acceptance")
        unique.add(name)
        spec.validate_files(row["files"], row["entry"], name)
    p.need(any(case["profile_rejection"] is None for case in doc["cases"])
           and any(case["profile_rejection"] is not None for case in doc["cases"]),
           "fixture must exercise both admission and profile rejection")
    return doc["cases"]


def observe(compiler, cases, root):
    tools = root / "no-toolchain"
    tools.mkdir()
    env = {k: v for k, v in os.environ.items()
           if k.upper() not in ("PATH", "CARGO", "RUSTC", "DUR_STORAGE_ROOT", "DUR_NET_ADDR")}
    env["PATH"] = str(tools)
    rows = []
    for case in cases:
        name = case["id"]
        work = root / name
        spec.stage_case(case, work)
        ordinary = spec.run(spec.case_command(compiler, case, "check-json"), work, env)
        p.need(ordinary.returncode == 0 and not ordinary.stderr
               and p.parse(ordinary.stdout) == {"ok": True, "diagnostic": None},
               f"{name}: ordinary program rejected")
        expected = case["profile_rejection"]
        deterministic = spec.run(spec.case_command(compiler, case, "check-deterministic-json"), work, env)
        p.need(deterministic.returncode == int(expected is not None) and not deterministic.stderr,
               f"{name}: deterministic result or stderr differs")
        obj = p.parse(deterministic.stdout)
        p.fields(obj, ("ok", "diagnostic"), "profile JSON")
        p.need(obj["ok"] is (expected is None), f"{name}: wrong profile success state")
        if expected is None:
            p.need(obj["diagnostic"] is None, f"{name}: unexpected diagnostic")
        else:
            report = obj["diagnostic"]
            checker.validate_diagnostic_fields(report, "profile")
            p.need(report["severity"] == "error" and report["message"] == expected,
                   f"{name}: wrong profile diagnostic, got {report!r}")
        rows.append({"id": name, "ordinary": "accepted",
                     "deterministic": "rejected" if expected else "accepted"})
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler", required=True, type=Path)
    opt = parser.parse_args()
    state = {"schema": 1, "complete": False, "publish_allowed": False, "passed": False}
    try:
        cases = fixtures(p.read(FIXTURE, p.MAX_JSON))
        with tempfile.TemporaryDirectory(prefix="dur215-profile-partition-") as work:
            rows = observe(opt.compiler.resolve(strict=True), cases, Path(work))
        state.update(passed=True, rows=rows,
                     profile_rejections=sum(row["deterministic"] == "rejected" for row in rows))
    except spec.ERRORS as err:
        state["error"] = str(err)
    print(json.dumps(state, sort_keys=True))
    return 0 if state["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
