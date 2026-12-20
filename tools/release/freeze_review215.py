#!/usr/bin/env python3
"""Read-only review bundle: copy validated fixture declarations, never freeze or publish."""
import argparse
import json
from pathlib import Path

import draft_inventory215 as inventory
import draft_release_crosswalk215 as crosswalk
import interface_review215 as interface_review
import native_draft215 as native
import preflight214 as p
import profile_partition215 as partition
import stable_spec215 as spec
import transaction_review215 as transaction_review


def review(repo, commit):
    audited = crosswalk.audit(repo, commit)
    summary = inventory.inventory(repo, commit, include_witnesses=True, include_coverage=True)
    links = p.parse(p.blob(repo, commit, crosswalk.CROSSWALK))
    profiles = {row["profile"]: row for row in summary["profiles"]}
    rule_ids = {rule for profile in profiles.values() for rule in profile["rule_ids"]}
    cases, ids, unresolved, origin = [], set(), [], {}
    declared = {rule: set() for rule in sorted(rule_ids)}

    def add(row, path, source_id):
        ident, rule = row["id"], row["rule"]
        p.need(ident not in ids, f"duplicate review fixture ID: {ident}")
        p.need(rule in declared, f"unindexed review rule: {rule}")
        ids.add(ident)
        cases.append(row)
        declared[rule].add(row["operation"])
        origin[ident] = [path, source_id]

    for key in sorted(native.TRANCHES):
        profile = profiles[key + "-draft"]
        path = profile["fixtures_path"]
        data = p.parse(p.blob(repo, commit, path))
        for row in data["cases"]:
            add(row, path, row["id"])
    ownership = profiles["named-ownership-draft"]
    path = ownership["fixtures_path"]
    data = p.parse(p.blob(repo, commit, path))
    for row in data["cases"]:
        pair = data["conflict_ranges"].get(row["id"])
        if pair:
            row = {**row, "expected": {**row["expected"], **pair}}
        add(row, path, row["id"])
    interfaces = interface_review.bundle(repo, commit)
    transactions = transaction_review.bundle(repo, commit)
    for key in sorted(inventory.SPECIAL - {"named-ownership", "module-interfaces", "dur3-source-args"}):
        profile = profiles[key + "-draft"]
        unresolved.append({"profile": key, "reason": "specialized observation requires lossless adapter",
                           "path": profile["fixtures_path"], "witnesses_by_rule": profile["witnesses_by_rule"]})
    # Explicitly preserve BOTH sides of linked profile partitions. Source-only
    # specialized observations cannot be reclassified as native runtime tests.
    unassigned = []
    for row in partition.fixtures(p.blob(repo, commit, partition.FIXTURE_PATH)):
        if "draft_rule" not in row and "admission_rule" not in row:
            unassigned.append(row)
            continue
        base = {"entry": row["entry"], "files": row["files"],
                "rule": row.get("draft_rule", row.get("admission_rule"))}
        why = row["profile_rejection"]
        restrictive = ("profile-accept", None) if why is None else (
            "profile-reject", {"stage": "profile", "message": why})
        for side, op, expected in (
                ("ordinary", "check-accept", None),
                ("restricted", *restrictive)):
            add({**base, "id": "partition-" + row["id"] + "-" + side,
                 "operation": op, "expected": expected}, partition.FIXTURE_PATH, row["id"])

    pairs = {(rule, op) for rule, ops in declared.items() for op in ops}
    spec.validate_fixture_cases({"schema": 1, "version": spec.VERSION, "cases": cases}, pairs)
    outcome = {rule: set() for rule in declared}
    for row in cases:
        op = row["operation"]
        positive = op.endswith("-accept") or (op in ("native-run", "host-runtime") and row["expected"]["exit"] == 0)
        outcome[row["rule"]].add("positive" if positive else "negative")
    limitations = {rule: sorted({"positive", "negative"} - seen) for rule, seen in outcome.items()
                   if seen != {"positive", "negative"}}
    return {
        "schema": "dur-freeze-review/1", "candidate": spec.VERSION, "commit": commit, "tree": audited["tree"],
        "normative": False, "complete": False, "executed": False, "publish_allowed": False,
        "distinct_draft_rules": len(declared), "original_topics": audited["topics"],
        "original_topic_gaps": links["sources"], "original_sources_sha256": links["source_sha256"],
        "represented_rules": sum(bool(ops) for ops in declared.values()), "reusable_cases": len(cases),
        "missing_outcomes_in_reusable_cases": limitations,
        "unrepresented_operations": sorted(spec.OPERATIONS - {op for _, op in pairs}),
        # Deliberately separate: specialized contracts are not stable-schema operations.
        "transaction_review": transactions, "transaction_rules": len(transactions["rules"]),
        "transaction_cases": len(transactions["cases"]),
        "transaction_steps": sum(len(row["steps"]) for row in transactions["cases"]),
        "module_interface_review": interfaces, "module_interface_rules": len(interfaces["rules"]),
        "module_interface_cases": len(interfaces["cases"]),
        "specialized_observations": unresolved, "unassigned_profile_observations": unassigned,
        "draft_rule_operations": {rule: sorted(ops) for rule, ops in declared.items()},
        "fixture_origin": origin, "fixture_declarations": cases,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--commit", required=True, help="exact source commit")
    parser.add_argument("--repo", type=Path, default=spec.ROOT)
    parser.add_argument("--full", action="store_true", help="include sources, gaps and all fixture declarations")
    args = parser.parse_args()
    try:
        result = review(args.repo, args.commit)
    except spec.ERRORS as error:
        parser.exit(2, f"freeze review refused: {error}\n")
    if not args.full:
        for key in ("transaction_review", "module_interface_review", "original_topic_gaps", "specialized_observations", "unassigned_profile_observations", "fixture_origin",
                    "fixture_declarations", "draft_rule_operations"):
            del result[key]
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
