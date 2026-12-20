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
import native_plan215 as native_plan
import preflight214 as p
import profile_partition215 as partition
import stable_spec215 as spec

DOCS = "docs/specification"
PREFIX = f"DUR-{spec.VERSION}-"
SUFFIX = "-cases.json"
SPECIAL = frozenset({"named-ownership", "module-interfaces", "dur3-source-args"})


def observation(key, case):
    if key == "module-interfaces":
        return "interface-reject" if case["expected"]["exit"] else "interface-accept"
    if key == "dur3-source-args":
        return "source-accept" if case["source_error"] is None else "source-reject"
    return case["operation"]


def primary_outcome(case, operation):
    """Classify a declared assertion without treating a runtime trap as admission."""
    if operation in {"check-accept", "interface-accept", "source-accept"}:
        return "accepted"
    if operation in {"check-reject", "interface-reject", "source-reject"}:
        return "rejected"
    p.need(operation in {"native-run", "host-runtime"}, "unknown draft observation")
    return "executed" if case["expected"]["exit"] == 0 else "trapped"


def transaction_step_outcomes(steps):
    return [{"index": index,
             "outcome": "request-rejected" if step["error"] is not None else step["receipt"]["outcome"]}
            for index, step in enumerate(steps)]


def coverage_report(profiles):
    taxonomy = ("accepted", "rejected", "executed", "trapped")
    grouped = {kind: [] for kind in taxonomy}
    no_positive, no_negative = [], []
    transaction_negative = []
    for profile in profiles:
        for rule, cases in profile["witnesses_by_rule"].items():
            outcomes = {case["asserted_outcome"] for case in cases}
            for kind in taxonomy:
                if kind in outcomes:
                    grouped[kind].append(rule)
            if any(case.get("legacy_source_checks")
                   or any(step["outcome"] in {"request-rejected", "rolled_back"}
                          for step in case.get("portable_request_outcomes", ()))
                   for case in cases):
                transaction_negative.append(rule)
            if not outcomes & {"accepted", "executed"}:
                no_positive.append(rule)
            if not outcomes & {"rejected", "trapped"}:
                no_negative.append(rule)
    return {
        "classification": "declared primary outcomes and separately named supplemental assertions; not observed results or normative requirements",
        "rules_by_outcome": {kind: sorted(rules) for kind, rules in grouped.items()},
        "no_positive_witness": sorted(no_positive),
        "no_negative_witness": sorted(no_negative),
        "rules_with_negative_transaction_observation": sorted(transaction_negative),
    }


def paired_profile_links(cases, rule_ids):
    """Keep a profile rejection separate from an ordinary compile rejection."""
    links = {}
    for case in cases:
        rule = case.get("draft_rule")
        if rule is None:
            continue
        p.need(rule in rule_ids, f"{case['id']}: profile fixture links an unknown draft rule: {rule}")
        links.setdefault(rule, []).append({
            "id": case["id"], "ordinary": "accepted", "deterministic": "rejected",
            "expected_message": case["profile_rejection"],
        })
    return {rule: sorted(witnesses, key=lambda row: row["id"])
            for rule, witnesses in sorted(links.items())}


def describe(key, cases, definition, include_witnesses=False):
    """Call the same inventory validator the draft runner uses."""
    extras = Counter()
    position_ids = set()
    if key in native.TRANCHES:
        items = native.tranche(key, cases, definition)["cases"]
    elif key == "named-ownership":
        items, ranges = ownership.tranche(cases, definition)
        position_ids = set(ranges)
        extras["position_pairs"] = len(ranges)
    elif key == "module-interfaces":
        items = interfaces.inventory(cases, definition)
    elif key == "dur3-source-args":
        items = transactions.inventory(cases, definition)
        extras["portable_requests"] = sum(len(case["steps"]) for case in items)
        extras["legacy_source_checks"] = sum(len(case["legacy"]) for case in items)
    else:
        raise ValueError(f"unrecognized draft fixture profile: {key}")
    counts = Counter(observation(key, case) for case in items)
    details = {}
    if include_witnesses:
        by_rule = {rule: [] for rule in sorted(cases["rules"])}
        for case in sorted(items, key=lambda row: row["id"]):
            operation = observation(key, case)
            witness = {"id": case["id"], "operation": operation,
                       "asserted_outcome": primary_outcome(case, operation)}
            if case["id"] in position_ids:
                witness["checks_primary_and_related_range"] = True
            if key == "module-interfaces":
                witness["command"] = case["args"][0]
            if key == "dur3-source-args":
                witness.update({"portable_requests": len(case["steps"]),
                                "legacy_source_checks": sorted(case["legacy"]),
                                "portable_request_outcomes": transaction_step_outcomes(case["steps"])})
            by_rule[case["rule"]].append(witness)
        p.need(all(by_rule.values()), "draft rule without an indexed witness")
        stem = f"{DOCS}/{PREFIX}{key}"
        details = {"rules_path": f"{stem}.md", "fixtures_path": f"{stem}{SUFFIX}",
                   "witnesses_by_rule": by_rule}
    return {
        "profile": cases["schema"],
        "rule_ids": sorted(cases["rules"]),
        "cases": len(items),
        "case_operations": dict(sorted(counts.items())),
        **extras,
        **details,
    }


def inventory(repo, commit, include_witnesses=False, include_coverage=False):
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
                           p.blob(repo, commit, f"{stem}.md").decode("utf-8"),
                           include_witnesses or include_coverage)
        except spec.ERRORS as err:
            raise ValueError(f"{key}: {err}") from err
        rows.append(row)
    identities = {rule for row in rows for rule in row["rule_ids"]}
    p.need(len(identities) == sum(len(row["rule_ids"]) for row in rows),
           "a rule ID appears in multiple draft profiles")
    result = {"schema": "dur-2.1.5-draft-inventory-summary/1", "commit": commit, "tree": tree,
              "complete": False, "executed": False, "publish_allowed": False,
              "distinct_draft_rules": len(identities),
              "draft_cases": sum(row["cases"] for row in rows), "profiles": rows}
    # Validate rule links even for compact inventory and crosswalk callers.
    profile_rows = partition.fixtures(p.blob(repo, commit, partition.FIXTURE_PATH))
    profile_links = paired_profile_links(profile_rows, identities)
    admissions = {}
    for case in profile_rows:
        if "admission_rule" in case:
            rule = case["admission_rule"]
            p.need(rule in identities, f"{case['id']}: admission links an unknown draft rule: {rule}")
            admissions.setdefault(rule, []).append(case["id"])
    plan_rows = native_plan.fixtures(p.blob(repo, commit, native_plan.FIXTURE_PATH), identities)
    plan_links = {row["draft_rule"]: {"id": row["id"], "entries": ["source", "package"],
                                     "edge": "verified-ir", "over": "checked-ast",
                                     "over_reason": "aggregate-projection-limit"}
                  for row in plan_rows}
    if include_witnesses:
        result["renderer_plan_witnesses"] = {
            "fixtures_path": native_plan.FIXTURE_PATH, "witnesses_by_rule": plan_links}
        result["paired_profile_admissions"] = {
            "fixtures_path": partition.FIXTURE_PATH, "witnesses_by_rule": admissions}
        result["paired_profile_witnesses"] = {
            "fixtures_path": partition.FIXTURE_PATH, "witnesses_by_rule": profile_links}
    if include_coverage:
        coverage = coverage_report(rows)
        coverage["rules_with_paired_profile_rejection"] = sorted(profile_links)
        coverage["rules_with_renderer_boundary_witnesses"] = sorted(plan_links)
        coverage["no_primary_negative_or_paired_profile_rejection"] = sorted(
            set(coverage["no_negative_witness"]) - profile_links.keys())
        coverage["no_indexed_negative_assertion"] = sorted(
            set(coverage["no_primary_negative_or_paired_profile_rejection"])
            - set(coverage["rules_with_negative_transaction_observation"]))
        result["assertion_coverage"] = coverage
    if include_coverage and not include_witnesses:
        for row in rows:
            for field in ("witnesses_by_rule", "fixtures_path", "rules_path"):
                del row[field]
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--commit", required=True, help="exact source commit; never reads working-tree fixtures")
    parser.add_argument("--repo", type=Path, default=spec.ROOT)
    parser.add_argument("--include-witnesses", action="store_true",
                        help="include exact case IDs, operations and fixture paths for each rule")
    parser.add_argument("--assertion-coverage", action="store_true",
                        help="report primary positive/negative assertion gaps, never conformance")
    opts = parser.parse_args()
    try:
        print(json.dumps(inventory(opts.repo, opts.commit, opts.include_witnesses, opts.assertion_coverage), sort_keys=True))
    except spec.ERRORS as err:
        parser.exit(2, f"draft inventory refused: {err}\n")


if __name__ == "__main__":
    sys.exit(main())
