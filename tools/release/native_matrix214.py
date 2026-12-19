#!/usr/bin/env python3
"""Check all four native-host observations against the actual candidate ZIPs. Never authorizes release."""
import argparse
import json
import re
from pathlib import Path
import subprocess
import sys
from zipfile import BadZipFile
from zlib import error as ZlibError

import preflight214 as p
import stable_native214 as native


def frozen_identity(repo, commit, tree):
    identity = native.source_identity(repo, commit, tree)
    # Subsequent host builds should not consume an invalid/partial operation inventory.
    # This is only a shape check: it does not show the rules are semantically complete.
    inventory = p.parse(p.blob(repo, commit, p.NORMATIVE))
    ops = {"check-accept", "check-reject", "native-run", "host-runtime"}
    used = set()
    for rule, operations in inventory["rules"].items():
        p.need(type(rule) is str and re.fullmatch(r"DUR-[A-Z0-9-]+", rule)
               and type(operations) is list and bool(operations)
               and all(type(op) is str and op in ops for op in operations)
               and len(set(operations)) == len(operations), "invalid normative rule/operation")
        used.update(operations)
    p.need(used == ops, "missing normative operation family")
    return identity


def collect(inputs, identity, attempt):
    p.need(type(attempt) is int and attempt > 0, "expected positive run attempt")
    p.need(inputs.is_dir() and not inputs.is_symlink(), "expected observations directory")
    dirs = {f"stable-native-{variant}-attempt-{attempt}": variant for variant in p.HOSTS}
    p.need({d.name for d in inputs.iterdir()} == dirs.keys(), "missing, stale or unexpected host artifact directory")
    result = {}
    for dirname, variant in sorted(dirs.items()):
        root = inputs / dirname
        name = f"DUR-Next-{p.VERSION}-{variant}.zip"
        p.need(root.is_dir() and not root.is_symlink()
               and {item.name for item in root.iterdir()} == {name, "host-observation.json"},
               "unexpected host artifact contents")
        raw = p.read(root / "host-observation.json", p.MAX_JSON)
        doc = p.parse(raw)
        p.fields(doc, ("schema", "kind", "candidate", "variant", "host", "rustc", "compiler_version",
                       "checks", "asset", "fresh_source_export", "fresh_build_directory",
                       "actions_provenance_attested", "publish_allowed"), "host observation")
        p.need(type(doc["schema"]) is int and doc["schema"] == 1
               and doc["kind"] == "stable-native-host-observation"
               and doc["candidate"] == identity and doc["variant"] == variant
               and doc["host"] == p.repro214.VARIANTS[variant] and doc["compiler_version"] == p.CLI_VERSION,
               "wrong candidate, stable version or host")
        p.need(type(doc["rustc"]) is str and f"release: {p.repro214.PIN}" in doc["rustc"].splitlines()
               and f"host: {doc['host']}" in doc["rustc"].splitlines(), "wrong Rust release/native host")
        for flag, value in (("fresh_source_export", True), ("fresh_build_directory", True),
                            ("actions_provenance_attested", False), ("publish_allowed", False)):
            p.need(doc[flag] is value, "unsupported self-attestation or stale build")
        p.fields(doc["checks"], native.CHECKS, "host checks")
        p.need(all(obs is True for obs in doc["checks"].values()), "unsuccessful host check")
        asset = p.verify_asset(p.read(root / name, p.MAX_ZIP), variant)
        p.need(asset == doc["asset"], "host observation differs from actual ZIP bytes")
        result[variant] = {"zip_sha256": asset["sha256"], "observation_sha256": p.digest(raw)}
    return {"schema": 1, "kind": "stable-native-matrix-observations", "candidate": identity,
            "hosts": result, "actions_provenance_attested": False, "publish_allowed": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=native.ROOT)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--tree", required=True)
    parser.add_argument("--inputs", type=Path, help="directory downloaded from the current workflow attempt")
    parser.add_argument("--attempt", type=int)
    args = parser.parse_args()
    try:
        p.need((args.inputs is None) == (args.attempt is None), "--inputs and --attempt are used together")
        identity = frozen_identity(args.repo, args.commit, args.tree)
        report = (collect(args.inputs, identity, args.attempt) if args.inputs is not None
                  else {"candidate": identity, "inventory_shape_valid": True, "publish_allowed": False})
        print(json.dumps(report, sort_keys=True))
        return 0
    except (ValueError, KeyError, TypeError, AttributeError, OSError, RuntimeError,
            BadZipFile, ZlibError, subprocess.SubprocessError) as err:
        print(json.dumps({"publish_allowed": False, "error": str(err)}, sort_keys=True), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
