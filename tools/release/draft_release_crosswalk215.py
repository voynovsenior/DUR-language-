#!/usr/bin/env python3
"""Index original spec requirements and detect drift without accepting a release."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sys

import draft_inventory215 as inventory
import preflight214 as p
import stable_spec215 as spec

CROSSWALK = "docs/release-crosswalk-2.1.5.json"
GATES = "docs/stability-gates-2.1.5.json"
SOURCES = {
    "specifications/LANGUAGE.md": r"^## (.+)$",
    "specifications/GRAMMAR.ebnf": r"^([a-z][a-z_-]*)[ \t]*=",
    "specifications/COMPILER.md": r"^(Rust workspace|DVM|DURchain)\b",
    "specifications/SECURITY-MODEL.md": r"^(Draft, not a proof|Capabilities must be host-issued)\b",
    # Markdown completion is not acceptance and never removes a release obligation.
    "ROADMAP.md": r"^- \[[ xX]\] (.+)$",
}


def audit(repo, commit):
    draft = inventory.inventory(repo, commit)
    data = p.parse(p.blob(repo, commit, CROSSWALK))
    gates = {r["id"] for r in p.tracked_gates(repo, commit, version=spec.VERSION, gates_path=GATES)}
    p.fields(data, ("schema", "normative", "sources", "source_sha256"), "draft crosswalk")
    p.need(data["schema"] == "dur-2.1.5-release-crosswalk-draft/2"
           and data["normative"] is False and type(data["sources"]) is dict
           and type(data["source_sha256"]) is dict
           and set(data["sources"]) == set(data["source_sha256"]) == set(SOURCES),
           "expected draft crosswalk against all original specifications and the roadmap")
    profiles = {r["profile"]: r["cases"] for r in draft["profiles"]}
    totals = {}
    seen_gates = set()
    for name, pattern in SOURCES.items():
        raw = p.blob(repo, commit, name)
        topics = re.findall(pattern, raw.decode("utf-8"), flags=re.MULTILINE)
        rows = data["sources"][name]
        p.need(type(rows) is list and all(type(row) is dict for row in rows), f"{name}: bad topic list")
        p.need(topics and len(set(topics)) == len(topics)
               and [row.get("topic") for row in rows] == topics, f"{name}: indexed topics changed")
        p.need(data["source_sha256"][name] == hashlib.sha256(raw).hexdigest(),
               f"{name}: source content changed; reconcile the crosswalk before updating its digest")
        totals[name] = len(rows)
        for row in rows:
            p.fields(row, ("topic", "gates", "draft_profiles", "remaining"), "draft crosswalk entry")
            ids = row["gates"]
            draft_ids = row["draft_profiles"]
            p.need(type(ids) is list and ids and len(ids) == len(set(ids)) and set(ids) <= gates,
                   f"{row['topic']}: unknown or missing gate link")
            p.need(type(draft_ids) is list and len(draft_ids) == len(set(draft_ids))
                   and set(draft_ids) <= profiles.keys(), f"{row['topic']}: unknown draft fixtures")
            p.need(type(row["remaining"]) is str and 0 < len(row["remaining"].strip()) <= 500,
                   f"{row['topic']}: state the remaining gap")
            seen_gates.update(ids)
    p.need(len(gates) == 17 and seen_gates == gates, "not all original stable gates are linked")
    return {"schema": 2, "commit": commit, "tree": draft["tree"], "topics": totals,
            "mapped_gates": len(seen_gates), "distinct_draft_rules": draft["distinct_draft_rules"],
            "draft_cases": draft["draft_cases"], "normative": False,
            "executed": False, "publish_allowed": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--repo", type=Path, default=spec.ROOT)
    opts = parser.parse_args()
    try:
        print(json.dumps(audit(opts.repo, opts.commit), sort_keys=True))
    except spec.ERRORS as err:
        parser.exit(2, f"draft crosswalk refused: {err}\n")


if __name__ == "__main__":
    sys.exit(main())
