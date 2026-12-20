#!/usr/bin/env python3
"""Execute partial 2.1.5 language tranches with the same runner as stable fixtures."""
import argparse
import json
from pathlib import Path
import os
import re
import sys
import tempfile

import preflight214 as p
import stable_spec215 as spec

TRANCHES = {
    "scalar-core": r"DUR-SCALAR-[A-Z]+",
    "generic-enums": r"DUR-GENUM-[A-Z]+",
    "scoped-modules": r"DUR-SCOPE-[A-Z]+",
    "portable-text": r"DUR-TEXT-[A-Z]+",
    "standard-sums": r"DUR-SUM-[A-Z]+",
    "scalar-arrays": r"DUR-ARRAY-[A-Z]+",
    "trait-receivers": r"DUR-RECEIVER-[A-Z]+",
    "copy-records": r"DUR-RECORD-[A-Z]+",
    "projected-loans": r"DUR-PROVENANCE-[A-Z]+",
    "projected-arrays": r"DUR-PARRAY-[A-Z]+",
    "shallow-scalar-sums": r"DUR-ISUM-[A-Z]+",
    "ordinary-values": r"DUR-VALUES-[A-Z]+",
    "numeric-loans": r"DUR-NUMREF-[A-Z]+",
    "numeric-contexts": r"DUR-NUMCTX-[A-Z]+",
    "ordinary-constants": r"DUR-CONST-[A-Z]+",
    "int-map": r"DUR-IMAP-[A-Z]+",
}
CHECKS = frozenset(("check-accept", "check-reject"))
EXECUTION = {"portable-text": "host-runtime", "int-map": "host-runtime"}


def tranche(key, doc, definition):
    profile = key + "-draft"
    p.fields(doc, ("schema", "candidate", "complete", "rules", "cases"), profile)
    p.need(doc["schema"] == profile and doc["candidate"] == spec.VERSION and doc["complete"] is False,
           "expected an explicitly partial 2.1.5 tranche")
    rules = doc["rules"]
    ids = re.findall(r"^### `(" + TRANCHES[key] + r")`\r?$", definition, re.M)
    p.need(type(rules) is dict and ids and len(ids) == len(set(ids)) and set(ids) == rules.keys(),
           "rule IDs must match their exact text headings")
    allowed = CHECKS | {EXECUTION.get(key, "native-run")}
    pairs = set()
    for rule, ops in rules.items():
        p.need(type(ops) is list and ops and all(type(o) is str and o in allowed for o in ops)
               and len(ops) == len(set(ops)), "invalid tranche rule operations")
        pairs.update((rule, op) for op in ops)
    p.need({o for _, o in pairs} == allowed, "draft must cover acceptance, rejection and execution")
    cases = spec.validate_fixture_cases({"schema": 1, "version": spec.VERSION, "cases": doc["cases"]}, pairs)
    return {"cases": cases}


def run_cases(compiler, info):
    with tempfile.TemporaryDirectory(prefix="dur215-native-tranche-") as name:
        work = Path(name)
        env = {**os.environ, "LC_ALL": "C.UTF-8", "CARGO_NET_OFFLINE": "true"}
        for k in ("DUR_STORAGE_ROOT", "DUR_NET_ADDR", "GH_TOKEN", "GITHUB_TOKEN"):
            env.pop(k, None)
        version = spec.run([compiler, "--version"], work, env)
        p.need(version.returncode == 0 and not version.stderr and version.stdout in
               ((spec.CLI_VERSION + "\n").encode(), (spec.CLI_VERSION + "-dev\n").encode()),
               "expected a DUR Next 2.1.5 development or stable compiler")
        return {"compiler": version.stdout.decode().strip(), "results": spec.execute(compiler, info, work, env)}


def main(key=None):
    parser = argparse.ArgumentParser(description=__doc__)
    if key is None:
        parser.add_argument("--tranche", choices=sorted(TRANCHES), required=True)
    parser.add_argument("--compiler", type=Path, required=True)
    opt = parser.parse_args()
    key = key or opt.tranche
    doc = spec.ROOT / "docs" / "specification" / ("DUR-2.1.5-" + key + ".md")
    cases = doc.with_name(doc.stem + "-cases.json")
    state = {"profile": key + "-draft", "complete": False, "publish_allowed": False}
    try:
        info = tranche(key, p.parse(p.read(cases, p.MAX_JSON)), p.read(doc, p.MAX_JSON).decode("utf-8"))
        result = run_cases(opt.compiler.resolve(strict=True), info)
        print(json.dumps({**state, **result, "passed": True, "cases": len(info["cases"])}, sort_keys=True))
        return 0
    except spec.ERRORS as err:
        print(json.dumps({**state, "passed": False, "error": str(err)}, sort_keys=True))
        return 2


if __name__ == "__main__":
    sys.exit(main())
