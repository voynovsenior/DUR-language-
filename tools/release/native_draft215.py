#!/usr/bin/env python3
"""Execute partial 2.1.5 language tranches with the same runner as stable fixtures."""
import argparse
from itertools import groupby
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
    "byte-composition": r"DUR-BYTECOMP-[A-Z]+",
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
    "int-vector-lookups": r"DUR-INTVEC-[A-Z]+",
    "fixed-integer-bytes": r"DUR-INTBYTES-[A-Z]+",
    "diagnostic-spans": r"DUR-DIAGSPAN-[A-Z]+",
    "boolean-match": r"DUR-BOOLMATCH-[A-Z]+",
    "vector-prefixes": r"DUR-VECPREFIX-[A-Z]+",
    "storage-metadata": r"DUR-STORAGEMETA-[A-Z]+",
    "process-arguments": r"DUR-ARGV-[A-Z]+",
    "uleb128": r"DUR-ULEB-[A-Z]+",
    "recoverable-json": r"DUR-JSON-[A-Z]+",
    "integer-ranges": r"DUR-INTRANGE-[A-Z]+",
    "unsigned-float-casts": r"DUR-UFLOAT-[A-Z]+",
    "narrow-float-casts": r"DUR-NFLOAT-[A-Z]+",
    "wide-float-casts": r"DUR-WFLOAT-[A-Z]+",
    "u256-float-casts": r"DUR-U256FLOAT-[A-Z]+",
}
CHECKS = frozenset(("check-accept", "check-reject"))
EXECUTION = {"portable-text": "host-runtime", "byte-composition": "host-runtime", "int-map": "host-runtime",
             "int-vector-lookups": "host-runtime",
             "fixed-integer-bytes": "host-runtime", "vector-prefixes": "host-runtime",
             "storage-metadata": "host-runtime", "process-arguments": "host-runtime",
             "uleb128": "host-runtime", "recoverable-json": "host-runtime",
             "u256-float-casts": "host-runtime"}


def tranche(key, doc, definition):
    profile = key + "-draft"
    p.fields(doc, ("schema", "candidate", "complete", "rules", "cases"), profile)
    p.need(doc["schema"] == profile and doc["candidate"] == spec.VERSION and doc["complete"] is False,
           "expected an explicitly partial 2.1.5 tranche")
    rules = doc["rules"]
    ids = re.findall(r"^### `(" + TRANCHES[key] + r")`\r?$", definition, re.M)
    p.need(type(rules) is dict and ids and len(ids) == len(set(ids)) and set(ids) == rules.keys(),
           "rule IDs must match their exact text headings")
    check_only = key == "diagnostic-spans"
    allowed = CHECKS if check_only else CHECKS | {EXECUTION.get(key, "native-run")}
    pairs = set()
    for rule, ops in rules.items():
        p.need(type(ops) is list and ops and all(type(o) is str and o in allowed for o in ops)
               and len(ops) == len(set(ops)), "invalid tranche rule operations")
        pairs.update((rule, op) for op in ops)
    p.need({o for _, o in pairs} == allowed, "draft must cover all allowed operations")
    if check_only:
        p.need(all(set(ops) == CHECKS for ops in rules.values()),
               "each diagnostic rule needs an accepted and a rejected fixture")
    cases = spec.validate_fixture_cases({"schema": 1, "version": spec.VERSION, "cases": doc["cases"]}, pairs)
    if check_only:
        p.need(all("primary" in c["expected"] for c in cases if c["operation"] == "check-reject"),
               "diagnostic rejections must assert the primary location or its absence")
    return {"cases": cases}


def eligible_for_host_batch(case):
    return case["operation"] == "host-runtime" and case["entry"] == "source"


def run_fast_host_group(compiler, cases, root, work, env):
    staged = []
    for case in cases:
        folder = root / case["id"]
        try:
            spec.stage_case(case, folder)
            spec.check_runtime_lowering(compiler, case, folder, env)
        except spec.ERRORS as err:
            raise ValueError(f"{case['id']}: {err}") from err
        binary = spec.candidate_binary(folder, "debug")
        staged.append((case, folder, binary))
    args = [path for _, folder, binary in staged for path in (folder / "main.dur", binary)]
    built = spec.run([compiler, "build-batch", "--profile", "debug", *args], work, env, timeout=600)
    p.need(built.returncode == 0, f"draft host batch {cases[0]['id']} … {cases[-1]['id']} could not build")
    for case, folder, binary in staged:
        try:
            spec.check_native_outcome(binary, folder, env, "debug", case["expected"], case.get("argv", ()))
        except spec.ERRORS as err:
            raise ValueError(f"{case['id']}: {err}") from err


def execute_draft_batch(compiler, info, work, env):
    empty, root = work / "no-toolchain", work / "cases"
    empty.mkdir()
    root.mkdir()
    results = []
    rows = zip(info["cases"], spec.result_list(info), strict=True)
    for batch_ok, group in groupby(rows, key=lambda row: eligible_for_host_batch(row[0])):
        items = list(group)
        for start in range(0, len(items), 16):
            chunk = items[start:start + 16]
            if batch_ok and len(chunk) > 1:
                run_fast_host_group(compiler, [case for case, _ in chunk], root, work, env)
                results.extend(wanted for _, wanted in chunk)
                continue
            for case, wanted in chunk:
                try:
                    spec.run_case(compiler, case, root / case["id"], env, empty)
                except spec.ERRORS as err:
                    raise ValueError(f"{case['id']}: {err}") from err
                results.append(wanted)
    spec.exact_results(results, info)
    return results


def run_cases(compiler, info, batch_host=False):
    with tempfile.TemporaryDirectory(prefix="dur215-native-tranche-") as name:
        work = Path(name)
        env = {**os.environ, "LC_ALL": "C.UTF-8", "CARGO_NET_OFFLINE": "true"}
        for k in ("DUR_STORAGE_ROOT", "DUR_NET_ADDR", "GH_TOKEN", "GITHUB_TOKEN"):
            env.pop(k, None)
        version = spec.run([compiler, "--version"], work, env)
        p.need(version.returncode == 0 and not version.stderr and version.stdout in
               ((spec.CLI_VERSION + "\n").encode(), (spec.CLI_VERSION + "-dev\n").encode()),
               "expected a DUR Next 2.1.5 development or stable compiler")
        execute = execute_draft_batch if batch_host else spec.execute
        return {"compiler": version.stdout.decode().strip(), "results": execute(compiler, info, work, env)}


def main(key=None):
    parser = argparse.ArgumentParser(description=__doc__)
    if key is None:
        parser.add_argument("--tranche", choices=sorted(TRANCHES), required=True)
    parser.add_argument("--compiler", type=Path, required=True)
    parser.add_argument("--batch-host", action="store_true",
                        help="reuse private build dependencies for consecutive source host fixtures")
    opt = parser.parse_args()
    key = key or opt.tranche
    doc = spec.ROOT / "docs" / "specification" / ("DUR-2.1.5-" + key + ".md")
    cases = doc.with_name(doc.stem + "-cases.json")
    state = {"profile": key + "-draft", "complete": False, "publish_allowed": False}
    try:
        info = tranche(key, p.parse(p.read(cases, p.MAX_JSON)), p.read(doc, p.MAX_JSON).decode("utf-8"))
        result = run_cases(opt.compiler.resolve(strict=True), info, opt.batch_host)
        print(json.dumps({**state, **result, "passed": True, "cases": len(info["cases"])}, sort_keys=True))
        return 0
    except spec.ERRORS as err:
        print(json.dumps({**state, "passed": False, "error": str(err)}, sort_keys=True))
        return 2


if __name__ == "__main__":
    sys.exit(main())
