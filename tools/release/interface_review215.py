#!/usr/bin/env python3
"""Replay the exact module-interface declarations exported by a full freeze review."""
import argparse
import json
from pathlib import Path

import module_interfaces215 as interfaces
import preflight214 as p
import review_executable215 as executable_input
import stable_spec215 as spec


def bundle(repo, commit):
    p.need(p.sha(commit, 40) and p.git(repo, "rev-parse", "--verify", commit + "^{commit}").decode().strip() == commit,
           "expected an exact commit")
    definition_path = interfaces.DOC.relative_to(spec.ROOT).as_posix()
    cases_path = interfaces.FIXTURES.relative_to(spec.ROOT).as_posix()
    definition = p.blob(repo, commit, definition_path)
    raw = p.blob(repo, commit, cases_path)
    source = p.parse(raw)
    cases = interfaces.inventory(source, definition.decode("utf-8"))
    return {"schema": "dur-interface-review/1", "profile": interfaces.PROFILE, "commit": commit,
            "definition_path": definition_path, "definition_sha256": p.digest(definition),
            "fixtures_path": cases_path, "fixtures_sha256": p.digest(raw),
            "normative": False, "executed": False, "publish_allowed": False,
            "rules": source["rules"], "cases": cases}


def check_binding(repo, commit, supplied):
    # Compare canonical serializations rather than dict equality (False == 0 in Python).
    expected = bundle(repo, commit)
    p.need(json.dumps(supplied, sort_keys=True) == json.dumps(expected, sort_keys=True),
           "module-interface review differs from exact candidate")
    return supplied["cases"]


def review_index(bound, replay, executable_sha256):
    """Index only successful exact CLI observations; never a stable acceptance record."""
    rows, results = bound["cases"], replay["results"]
    p.need(p.sha(executable_sha256, 64) and len(rows) == len(results), "incomplete interface replay")
    rules = {rule: {"accepted": [], "rejected": []} for rule in bound["rules"]}
    for case, result in zip(rows, results):
        expected = case["expected"]
        observation = result["observation"]
        p.need(result["passed"] is True and result["id"] == case["id"]
               and result["rule"] == case["rule"] and result["command"] == case["args"][0]
               and type(observation["exit"]) is int and observation["exit"] == expected["exit"]
               and observation["stdout_sha256"] == p.digest(expected["stdout"].encode())
               and observation["stderr_sha256"] == p.digest(expected["stderr"].encode()),
               f"{case['id']}: missing or mismatched replay observation")
        side = "accepted" if observation["exit"] == 0 else "rejected"
        rules[case["rule"]][side].append({"case": case["id"], "command": case["args"][0], **observation})
    p.need(all(group["accepted"] and group["rejected"] for group in rules.values()),
           "incomplete per-rule replay")
    return {"schema": "dur-module-interface-observation-index/1", "profile": bound["profile"],
            "normative": False, "publish_allowed": False,
            "fixture_commit": bound["commit"], "fixtures_path": bound["fixtures_path"],
            "fixtures_sha256": bound["fixtures_sha256"], "definition_path": bound["definition_path"],
            "definition_sha256": bound["definition_sha256"], "compiler": replay["compiler"],
            "executable_sha256": executable_sha256, "executable_commit_verified": False, "rules": rules}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--commit", required=True, help="exact source of fixtures, not a binary build attestation")
    parser.add_argument("--repo", type=Path, default=spec.ROOT)
    parser.add_argument("--review", type=Path, required=True, help="output of freeze_review215.py --full")
    parser.add_argument("--compiler", type=Path, required=True)
    args = parser.parse_args()
    try:
        report = p.parse(p.read(args.review, 64 * 1024 * 1024))
        p.need(report["commit"] == args.commit, "review is for another commit")
        rows = check_binding(args.repo, args.commit, report["module_interface_review"])
        with executable_input.snapshot(args.compiler) as (executable, sha256):
            result = interfaces.execute(executable, rows)
        index = review_index(report["module_interface_review"], result, sha256)
        print(json.dumps({"draft_observation_index": index, "commit": args.commit, "fixture_commit": args.commit,
                          "executable_sha256": sha256, "executable_commit_verified": False, "profile": interfaces.PROFILE, "cases": len(rows),
                          "executed": True, "normative": False, "publish_allowed": False, **result}, sort_keys=True))
    except spec.ERRORS as err:
        parser.exit(2, f"interface replay refused: {err}\n")


if __name__ == "__main__":
    main()
