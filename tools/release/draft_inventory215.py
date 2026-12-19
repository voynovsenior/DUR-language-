#!/usr/bin/env python3
"""Inventory candidate-bound draft fixtures without executing or accepting a release."""
import argparse
from collections import Counter
import json
from pathlib import Path
import re
import sys

import dur3_source_draft215 as transactions
import module_interfaces215 as interfaces
import named_ownership215 as ownership
import native_draft215 as native
import preflight214 as p
import stable_spec215 as spec

DOCS = "docs/specification"
PREFIX = f"DUR-{spec.VERSION}-"
SUFFIX = "-cases.json"
SPECIAL = frozenset({"named-ownership", "module-interfaces", "dur3-source-args"})


def describe(key, cases, definition):
    """Call the same inventory validator the draft runner uses."""
    extras = Counter()
    if key in native.TRANCHES:
        items = native.tranche(key, cases, definition)["cases"]
        counts = Counter(case["operation"] for case in items)
    elif key == "named-ownership":
        items, ranges = ownership.tranche(cases, definition)
        counts = Counter(case["operation"] for case in items)
        extras["position_pairs"] = len(ranges)
    elif key == "module-interfaces":
        items = interfaces.inventory(cases, definition)
        counts = Counter("interface-reject" if case["expected"]["exit"] else "interface-accept"
                         for case in items)
    elif key == "dur3-source-args":
        items = transactions.inventory(cases, definition)
        counts = Counter("source-accept" if case["source_error"] is None else "source-reject"
                         for case in items)
        extras["portable_requests"] = sum(len(case["steps"]) for case in items)
        extras["legacy_source_checks"] = sum(len(case["legacy"]) for case in items)
    else:
        raise ValueError(f"unrecognized draft fixture profile: {key}")
    return {
        "profile": cases["schema"],
        "rule_ids": sorted(cases["rules"]),
        "cases": len(items),
        "case_operations": dict(sorted(counts.items())),
        **extras,
    }


def inventory(repo, commit):
    p.need(re.fullmatch(r"[0-9a-f]{40}", commit) is not None, "a full immutable commit SHA is required")
    exact = p.git(repo, "rev-parse", "--verify", f"{commit}^{{commit}}").decode("ascii").strip()
    p.need(exact == commit, "input did not identify the selected commit")
    tree = p.git(repo, "rev-parse", "--verify", f"{commit}^{{tree}}").decode("ascii").strip()
    names = p.git(repo, "ls-tree", "-z", "--name-only", f"{commit}:{DOCS}").decode("utf-8").split("\0")
    expected = set(native.TRANCHES) | set(SPECIAL)
    names = {name[len(PREFIX):-len(SUFFIX)] for name in names
             if name.startswith(PREFIX) and name.endswith(SUFFIX)}
    unknown = names - expected - {"stable"}
    missing = expected - names
    p.need(not unknown and not missing,
           f"draft inventory mismatch: unknown={sorted(unknown)} missing={sorted(missing)}")
    rows = []
    for key in sorted(expected):
        stem = f"{DOCS}/{PREFIX}{key}"
        try:
            row = describe(key, p.parse(p.blob(repo, commit, f"{stem}{SUFFIX}")),
                           p.blob(repo, commit, f"{stem}.md").decode("utf-8"))
        except spec.ERRORS as err:
            raise ValueError(f"{key}: {err}") from err
        rows.append(row)
    identities = {rule for row in rows for rule in row["rule_ids"]}
    p.need(len(identities) == sum(len(row["rule_ids"]) for row in rows),
           "a rule ID appears in multiple draft profiles")
    return {"schema": "dur-2.1.5-draft-inventory-summary/1", "commit": commit, "tree": tree,
            "complete": False, "executed": False, "publish_allowed": False,
            "distinct_draft_rules": len(identities),
            "draft_cases": sum(row["cases"] for row in rows), "profiles": rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--commit", required=True, help="exact source commit; never reads working-tree fixtures")
    parser.add_argument("--repo", type=Path, default=spec.ROOT)
    opts = parser.parse_args()
    try:
        print(json.dumps(inventory(opts.repo, opts.commit), sort_keys=True))
    except spec.ERRORS as err:
        parser.exit(2, f"draft inventory refused: {err}\n")


if __name__ == "__main__":
    sys.exit(main())
