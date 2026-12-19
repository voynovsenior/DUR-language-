#!/usr/bin/env python3
"""Compare bounded consensus-profile evidence from native Linux x64 and arm64."""
import argparse
import hashlib
import json
from pathlib import Path
import platform
import re
import subprocess
import sys

PAIR = {
    "x86_64": "x86_64-unknown-linux-gnu",
    "aarch64": "aarch64-unknown-linux-gnu",
}
MAX_REPORT = 512 * 1024
PROFILE = "dur-consensus-v1"
TRANSACTION_PROFILE = "dur3-transaction-v1"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def unique_pairs(items):
    result = {}
    for key, value in items:
        require(key not in result, "duplicate JSON key")
        result[key] = value
    return result


def no_constant(value):
    raise ValueError("unexpected JSON constant: " + value)


def read(path):
    require(path.is_file() and not path.is_symlink(), "expected a regular report file")
    with path.open("rb") as stream:
        raw = stream.read(MAX_REPORT + 1)
    require(0 < len(raw) <= MAX_REPORT, "report missing or too large")
    doc = json.loads(raw, object_pairs_hook=unique_pairs, parse_constant=no_constant)
    require(type(doc) is dict, "expected a JSON object")
    return doc


def exact_commit(commit):
    require(bool(re.fullmatch(r"[a-f0-9]{40}", commit)), "use a full lower-case commit SHA")


def canonical(doc):
    return json.dumps(doc, sort_keys=True, ensure_ascii=True, separators=(",", ":"), allow_nan=False).encode("ascii")


def validate_report(doc, commit, mandatory, profile=PROFILE):
    require(doc.get("schema") == 1 and type(doc["schema"]) is int
            and doc.get("profile") == profile and doc.get("commit") == commit
            and doc.get("passed") is True, "wrong or failed profile report")
    cases = doc.get("cases")
    require(type(cases) is list and 0 < len(cases) <= 1024, "expected executed profile vectors")
    ids = set()
    for case in cases:
        require(type(case) is dict and type(case.get("id")) is str
                and re.fullmatch(r"[a-z0-9][a-z0-9._-]{0,95}", case["id"])
                and case.get("passed") is True and "observed" in case, "failed or malformed profile case")
        require(case["id"] not in ids, "duplicate profile case")
        ids.add(case["id"])
    missing = mandatory - ids
    require(not missing, "missing profile vectors: " + ", ".join(sorted(missing)))
    return canonical(doc)


def toolchain():
    output = subprocess.run(["rustc", "-vV"], text=True, capture_output=True, check=True, timeout=15)
    rows = dict(line.split(": ", 1) for line in output.stdout.splitlines() if ": " in line)
    return rows.get("host"), rows.get("release")


def collect(path, commit, cpu, rust, mandatory, profile=PROFILE):
    exact_commit(commit)
    require(platform.system() == "Linux" and platform.machine() == cpu, "runner CPU/OS does not match the lane")
    host, version = toolchain()
    require(host == PAIR[cpu] and version == rust, "native Rust host or pinned release mismatch")
    report = read(path)
    validate_report(report, commit, mandatory, profile)
    return {"schema": 1, "linux_cpu": cpu, "rust_host": host, "rust_release": version, "profile_report": report}


def compare(x64, arm64, commit, rust, mandatory, profile=PROFILE):
    exact_commit(commit)
    payloads = []
    for path, cpu in ((x64, "x86_64"), (arm64, "aarch64")):
        doc = read(path)
        require(doc.keys() == {"schema", "linux_cpu", "rust_host", "rust_release", "profile_report"}
                and type(doc["schema"]) is int and doc["schema"] == 1 and doc["linux_cpu"] == cpu
                and doc["rust_host"] == PAIR[cpu] and doc["rust_release"] == rust,
                "same, wrong or unpinned native architecture")
        report = doc["profile_report"]
        require(type(report) is dict, "profile report must be an object")
        payloads.append(validate_report(report, commit, mandatory, profile))
    require(payloads[0] == payloads[1], "replay evidence differs across native architectures")
    return {"schema": 1, "profile": profile, "commit": commit, "passed": True, "stable_release_verified": False,
            "architectures": list(PAIR), "cases": len(json.loads(payloads[0])["cases"]),
            "profile_report_sha256": hashlib.sha256(payloads[0]).hexdigest()}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    commands = cli.add_subparsers(dest="action", required=True)
    capture = commands.add_parser("collect")
    capture.add_argument("--report", type=Path, required=True)
    capture.add_argument("--cpu", choices=tuple(PAIR), required=True)
    comparison = commands.add_parser("compare")
    comparison.add_argument("--x64", type=Path, required=True)
    comparison.add_argument("--arm64", type=Path, required=True)
    for command in (capture, comparison):
        command.add_argument("--commit", required=True)
        command.add_argument("--profile", default=PROFILE, choices=(PROFILE, TRANSACTION_PROFILE))
        command.add_argument("--rust", required=True)
        command.add_argument("--require-case", action="append", default=[])
    args = cli.parse_args()
    # The named runner pins a complete vector inventory for its bounded profile.
    if args.profile == TRANSACTION_PROFILE:
        from core_acceptance214 import REQUIRED_TX
        mandatory = set(REQUIRED_TX)
    else:
        from consensus214 import REQUIRED_LEDGER_IDS, REQUIRED_VM_IDS
        mandatory = set(REQUIRED_VM_IDS) | set(REQUIRED_LEDGER_IDS)
    mandatory.update(args.require_case)
    try:
        require(bool(mandatory), "require explicitly named acceptance vectors")
        report = (collect(args.report, args.commit, args.cpu, args.rust, mandatory, args.profile)
                  if args.action == "collect"
                  else compare(args.x64, args.arm64, args.commit, args.rust, mandatory, args.profile))
    except (ValueError, KeyError, TypeError, RecursionError, OSError, subprocess.SubprocessError) as err:
        print(json.dumps({"passed": False, "stable_release_verified": False, "error": str(err)}, sort_keys=True))
        return 1
    print(json.dumps(report, sort_keys=True, ensure_ascii=True, allow_nan=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
