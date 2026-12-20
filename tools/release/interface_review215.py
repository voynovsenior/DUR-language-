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
        print(json.dumps({"commit": args.commit, "fixture_commit": args.commit,
                          "executable_sha256": sha256, "executable_commit_verified": False, "profile": interfaces.PROFILE, "cases": len(rows),
                          "executed": True, "normative": False, "publish_allowed": False, **result}, sort_keys=True))
    except spec.ERRORS as err:
        parser.exit(2, f"interface replay refused: {err}\n")


if __name__ == "__main__":
    main()
