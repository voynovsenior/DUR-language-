#!/usr/bin/env python3
"""Stage and verify an exact DUR 2.1.5 release evidence bundle. Never publishes."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
from zipfile import BadZipFile
from zlib import error as ZlibError

import preflight214 as p
import preflight215 as policy
from release_output215 import exact_inventory, new_stage, retain
from stable_pipeline215 import target

BUNDLE = "bundle.json"
SUMS = "SHA256SUMS"
MAX_SUMS = 4096
RELEASE = target(policy.VERSION)
NATIVE = "native.json"
ASSET_NAMES = {variant: RELEASE.asset_name(variant) for variant in sorted(p.HOSTS)}
REPORT_NAMES = {kind: f"{kind}.json" for kind in sorted(p.REPORTS)}
EXPECTED_FILES = {BUNDLE, SUMS, *REPORT_NAMES.values(), *ASSET_NAMES.values()}


def canonical(value):
    return (json.dumps(value, sort_keys=True, indent=2, allow_nan=False) + "\n").encode("utf-8")


def checksums(assets):
    return "".join(f"{asset['sha256']}  {asset['name']}\n" for asset in
                   sorted(assets.values(), key=lambda row: row["name"])).encode("ascii")


def copy_reference(source, stage, name, limit):
    raw = p.read(source / name, limit)
    with (stage / name).open("xb") as out:
        out.write(raw)
    return {"path": name, "sha256": p.digest(raw)}


def base_result(args, gates, blocked):
    return {"version": policy.VERSION, "commit": args.commit, "tree": args.tree,
            "verified": len(gates) - len(blocked), "required": len(gates), "publish_allowed": False}


def assemble(args):
    blocked, gates, identity, normative = policy.candidate_inputs(args.repo, args.commit, args.tree)
    result = base_result(args, gates, blocked)
    if blocked:
        return 1, {**result, "proposal_created": False, "blocked": blocked}
    native = exact_inventory(args.native_dir, {NATIVE, *ASSET_NAMES.values()})
    reports = exact_inventory(args.reports_dir, set(REPORT_NAMES.values()) - {NATIVE})
    output_parent = args.output_dir.parent.resolve(strict=True)
    p.need(all(source != output_parent and source not in output_parent.parents for source in (native, reports)),
           "release output must not be written inside retained evidence")
    with new_stage(args.output_dir) as (stage, destination):
        refs = {kind: copy_reference(native if name == NATIVE else reports, stage, name, p.MAX_JSON)
                for kind, name in REPORT_NAMES.items()}
        asset_refs = {variant: copy_reference(native, stage, name, p.MAX_ZIP)
                      for variant, name in ASSET_NAMES.items()}
        doc = {"schema": 1, "candidate": identity, "reports": refs, "assets": asset_refs}
        assets = policy.verify_contents(args.repo, stage, doc, identity, gates, normative)
        raw = canonical(doc)
        (stage / SUMS).write_bytes(checksums(assets))
        (stage / BUNDLE).write_bytes(raw)
        exact_inventory(stage, EXPECTED_FILES)
        retain(stage, destination, BUNDLE)
    return 0, {**result, "proposal_created": True, "proposal_sha256": p.digest(raw),
               "protected_approval_required": True, "asset_count": len(assets)}


def verify(args):
    p.need(p.sha(args.expected_bundle_sha256, 64), "expected independent reviewed SHA-256")
    blocked, gates, identity, normative = policy.candidate_inputs(args.repo, args.commit, args.tree)
    result = base_result(args, gates, blocked)
    if blocked:
        return 1, {**result, "eligible_for_manual_review": False, "blocked": blocked}
    root = exact_inventory(args.input_dir, EXPECTED_FILES)
    raw = p.read(root / BUNDLE, p.MAX_JSON)
    p.need(p.digest(raw) == args.expected_bundle_sha256, "bundle does not match the independently reviewed digest")
    doc = p.parse(raw)
    p.need(raw == canonical(doc), "not a canonical release bundle")
    for group, names in (("reports", REPORT_NAMES), ("assets", ASSET_NAMES)):
        p.fields(doc[group], names.keys(), f"release {group}")
        for key, name in names.items():
            p.need(doc[group][key]["path"] == name, f"unexpected {group} evidence filename")
    assets = policy.verify_contents(args.repo, root, doc, identity, gates, normative)
    p.need(p.read(root / SUMS, MAX_SUMS) == checksums(assets), "SHA256SUMS does not match the exact tested ZIPs")
    return 0, {**result, "eligible_for_manual_review": True,
               "assets": {variant: asset["sha256"] for variant, asset in assets.items()}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--repo", type=Path, default=Path(__file__).resolve().parents[2])
    common.add_argument("--commit", required=True, help="independently selected candidate object ID")
    common.add_argument("--tree", required=True, help="independently selected exact source tree")
    commands = parser.add_subparsers(dest="command", required=True)
    build = commands.add_parser("assemble", parents=[common])
    build.add_argument("--native-dir", type=Path, required=True, help="exact native receipt collector output")
    build.add_argument("--reports-dir", type=Path, required=True,
                       help="directory with independent review, specification and reproducibility receipts")
    build.add_argument("--output-dir", type=Path, required=True)
    check = commands.add_parser("verify", parents=[common])
    check.add_argument("--input-dir", type=Path, required=True, help="exact assembled release directory")
    check.add_argument("--expected-bundle-sha256", required=True, help="digest from protected maintainer review")
    args = parser.parse_args()
    try:
        code, result = assemble(args) if args.command == "assemble" else verify(args)
    except (ValueError, KeyError, TypeError, AttributeError, OSError, RuntimeError,
            ImportError, BadZipFile, ZlibError, subprocess.SubprocessError) as err:
        code, result = 2, {"publish_allowed": False, "error": str(err)}
    print(json.dumps(result, sort_keys=True))
    return code


if __name__ == "__main__":
    sys.exit(main())
