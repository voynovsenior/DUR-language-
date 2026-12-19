#!/usr/bin/env python3
"""Verify the explicitly partial scalar core, not the full stable specification."""
import argparse
import json
from pathlib import Path
import os
import re
import sys
import tempfile

import preflight214 as p
import stable_spec215 as spec

DOC = spec.ROOT / "docs" / "specification" / "DUR-2.1.5-scalar-core.md"
CASES = DOC.with_name("DUR-2.1.5-scalar-core-cases.json")
ALLOWED = frozenset(("check-accept", "check-reject", "native-run"))
PROFILE = "scalar-core-draft"


def tranche(doc, definition):
    p.fields(doc, ("schema", "candidate", "complete", "rules", "cases"), "draft scalar core")
    p.need(doc["schema"] == PROFILE and doc["candidate"] == spec.VERSION and doc["complete"] is False,
           "expected explicitly partial 2.1.5 scalar core")
    rules = doc["rules"]
    ids = re.findall(r"^### `(DUR-SCALAR-[A-Z]+)`$", definition, re.M)
    p.need(type(rules) is dict and ids and len(ids) == len(set(ids)) and set(ids) == rules.keys(),
           "scalar core rule IDs must match their exact text headings")
    pairs = set()
    for rule, ops in rules.items():
        p.need(type(ops) is list and ops and all(type(o) is str and o in ALLOWED for o in ops)
               and len(ops) == len(set(ops)), "invalid scalar core rule operations")
        pairs.update((rule, op) for op in ops)
    p.need({o for _, o in pairs} == ALLOWED, "draft must cover acceptance, rejection and execution")
    cases = spec.validate_fixture_cases({"schema": 1, "version": spec.VERSION, "cases": doc["cases"]}, pairs)
    return {"cases": cases}


def run_cases(compiler, info):
    with tempfile.TemporaryDirectory(prefix="dur215-scalar-core-") as name:
        work = Path(name)
        env = {**os.environ, "LC_ALL": "C.UTF-8", "CARGO_NET_OFFLINE": "true"}
        for k in ("DUR_STORAGE_ROOT", "DUR_NET_ADDR", "GH_TOKEN", "GITHUB_TOKEN"):
            env.pop(k, None)
        version = spec.run([compiler, "--version"], work, env)
        p.need(version.returncode == 0 and not version.stderr and version.stdout in
               ((spec.CLI_VERSION + "\n").encode(), (spec.CLI_VERSION + "-dev\n").encode()),
               "expected a DUR Next 2.1.5 development or stable compiler")
        return {"compiler": version.stdout.decode().strip(), "results": spec.execute(compiler, info, work, env)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler", type=Path, required=True)
    opt = parser.parse_args()
    state = {"profile": PROFILE, "complete": False, "publish_allowed": False}
    try:
        info = tranche(p.parse(p.read(CASES, p.MAX_JSON)), p.read(DOC, p.MAX_JSON).decode("utf-8"))
        result = run_cases(opt.compiler.resolve(strict=True), info)
        print(json.dumps({**state, **result, "passed": True, "cases": len(info["cases"])}, sort_keys=True))
        return 0
    except spec.ERRORS as err:
        print(json.dumps({**state, "passed": False, "error": str(err)}, sort_keys=True))
        return 2


if __name__ == "__main__":
    sys.exit(main())
