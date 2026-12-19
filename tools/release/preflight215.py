#!/usr/bin/env python3
"""Read-only, fail-closed eligibility check for the exact stable DUR 2.1.5 bundle."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
from zipfile import BadZipFile
from zlib import error as ZlibError

import preflight214 as p


VERSION = "2.1.5"
GATES = "docs/stability-gates-2.1.5.json"
NORMATIVE = "docs/specification/DUR-2.1.5-stable-rules.json"


def candidate_inputs(repo, commit, tree):
    p.need(p.sha(commit, 40) and p.sha(tree, 40), "use exact 40-character commit and tree IDs")
    p.need(p.git(repo, "rev-parse", "--verify", commit + "^{commit}").decode().strip() == commit,
           "candidate is not the exact commit")
    p.need(p.git(repo, "rev-parse", "--verify", commit + "^{tree}").decode().strip() == tree,
           "candidate source tree mismatch")
    gates = p.tracked_gates(repo, commit, version=VERSION, gates_path=GATES)
    blocked = [gate["id"] for gate in gates if gate["status"] != "verified"]
    if blocked:
        return blocked, gates, None, None
    normative = p.blob(repo, commit, NORMATIVE)
    identity = {"repository": p.REPO, "version": VERSION, "commit": commit, "tree": tree,
                "normative_sha256": p.digest(normative)}
    return [], gates, identity, p.parse(normative)


def verify_contents(repo, root, doc, identity, gates, normative):
    # Imported only on the accepting path: an absent producer cannot substitute for evidence.
    from stable_spec215 import validate_receipt
    from repro214 import profile_for_archive

    p.fields(doc, ("schema", "candidate", "reports", "assets"), "candidate bundle")
    p.need(type(doc["schema"]) is int and doc["schema"] == 1 and doc["candidate"] == identity,
           "candidate bundle identity mismatch")
    p.fields(doc["reports"], p.REPORTS, "report references")
    p.fields(doc["assets"], p.HOSTS, "candidate assets")
    reports = {key: p.parse(p.load_ref(root, ref, p.MAX_JSON)) for key, ref in doc["reports"].items()}
    assets = {}
    for variant, ref in doc["assets"].items():
        p.need(ref["path"] == f"DUR-Next-{VERSION}-{variant}.zip", "expected exact stable release asset name")
        assets[variant] = p.verify_asset(p.load_ref(root, ref, p.MAX_ZIP), variant, version=VERSION)
    validate_receipt(reports["specification"], identity, normative, repo=repo)
    p.check_native(reports["native"], identity, assets, version=VERSION)
    p.check_reproducibility(reports["reproducibility"], identity, assets,
                            version=VERSION, profile=profile_for_archive(VERSION))
    p.check_review(reports["review"], identity, gates, doc["reports"], assets)
    return assets


def verify(args):
    p.need(p.sha(args.expected_bundle_sha256, 64), "expected independent reviewed SHA-256")
    blocked, gates, identity, normative = candidate_inputs(args.repo, args.commit, args.tree)
    result = {"eligible_for_manual_review": False, "publish_allowed": False,
              "commit": args.commit, "tree": args.tree, "version": VERSION}
    if blocked:
        return {**result, "verified": len(gates) - len(blocked),
                "required": len(gates), "blocked": blocked}
    raw = p.read(args.bundle, p.MAX_JSON)
    p.need(p.digest(raw) == args.expected_bundle_sha256,
           "bundle does not match the independently reviewed digest")
    assets = verify_contents(args.repo, args.bundle.parent.resolve(strict=True),
                             p.parse(raw), identity, gates, normative)
    return {**result, "eligible_for_manual_review": True,
            "assets": {variant: asset["sha256"] for variant, asset in assets.items()}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--commit", required=True, help="independently selected candidate object ID")
    parser.add_argument("--tree", required=True, help="independently selected exact source tree")
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--expected-bundle-sha256", required=True, help="digest from protected maintainer review")
    args = parser.parse_args()
    try:
        report = verify(args)
        code = 0 if report["eligible_for_manual_review"] else 1
    except (ValueError, KeyError, TypeError, AttributeError, OSError, RuntimeError,
            ImportError, BadZipFile, ZlibError, subprocess.SubprocessError) as err:
        report = {"eligible_for_manual_review": False, "publish_allowed": False, "error": str(err)}
        code = 2
    print(json.dumps(report, sort_keys=True))
    return code


if __name__ == "__main__":
    sys.exit(main())
