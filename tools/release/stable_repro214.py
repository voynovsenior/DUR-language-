#!/usr/bin/env python3
"""Build and compare independent stable-candidate lanes. Never publishes a release."""
import argparse
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import tempfile
from types import SimpleNamespace
from zipfile import BadZipFile
import zlib

import native_matrix214 as matrix
import preflight214 as p
import repro214 as r
import stable_native214 as native
from stable_pipeline215 import VERSION_CHOICES, target

WORKFLOW = target(p.VERSION).workflow("repro")
PAIRS = tuple((variant, lane) for variant in sorted(p.HOSTS) for lane in ("a", "b"))
LANE_FILE = "lane.json"
MATRIX_FILE = "repro-observations.json"
IDENTIFY_JOB = "Identify exact stable candidate"
COMPARE_JOB = "Compare eight clean stable lanes"


def lane_name(variant, lane, attempt):
    return f"stable-repro-{variant}-{lane}-attempt-{attempt}"


def aggregate_name(attempt):
    return f"stable-repro-matrix-attempt-{attempt}"


def job_name(variant, lane):
    return f"Stable repro / {variant} / {lane}"


def positive(value):
    return type(value) is int and value > 0


def source_epoch(repo, commit):
    epoch = p.git(repo, "show", "-s", "--format=%ct", commit).decode().strip()
    p.need(epoch.isascii() and epoch.isdecimal(), "invalid commit source epoch")
    return epoch


def build(args, identity, epoch):
    release = target(identity["version"])
    p.need(positive(args.attempt), "expected positive run attempt")
    p.need(not os.path.lexists(args.output), "observation output must be new")
    with tempfile.TemporaryDirectory(prefix=f"dur214-repro-stable-{args.lane}-") as tmp:
        observation = native.build(SimpleNamespace(repo=args.repo, commit=args.commit, tree=args.tree,
                                                   variant=args.variant, output=Path(tmp) / "tested",
                                                   version=release.version))
        p.need(observation["candidate"] == identity and observation["compiler_version"] == release.compiler_version,
               "stable lane used another candidate or compiler")
        # Same locked Rust installation used by the build and smoke test.
        cargo = r.cmd(["rustup", "which", "--toolchain", r.PIN, "cargo"], capture=True)
        cargo_version = r.cmd([cargo, "-V"], capture=True)
        asset = observation["asset"]
        report = {"schema": 1, "profile": r.profile_for_archive(release.version), "variant": args.variant, "lane": args.lane,
                  "commit": args.commit, "tree": args.tree, "source_date_epoch": epoch,
                  "build": {"rustc": observation["rustc"], "cargo": cargo_version,
                            "linker_environment": r.platform_tooling(args.variant),
                            "image_os": os.environ.get("ImageOS", "local"),
                            "image_version": os.environ.get("ImageVersion", "local")},
                  "archive": {**{k: asset[k] for k in ("name", "size", "sha256", "members")},
                              "python": platform.python_version(), "zlib": zlib.ZLIB_RUNTIME_VERSION},
                  "cli": asset["cli"], "kind": "stable-repro-lane-observation",
                  "candidate": identity, "attempt": args.attempt, "compiler_version": release.compiler_version,
                  "publish_allowed": False}
        validate_lane(report, args.variant, args.lane, args.attempt, identity, epoch)
        r.write_json(args.output, report)


def validate_lane(doc, variant, lane, attempt, identity, epoch):
    release = target(identity["version"])
    p.fields(doc, ("schema", "kind", "profile", "variant", "lane", "commit", "tree",
                   "source_date_epoch", "build", "archive", "cli", "candidate", "attempt",
                   "compiler_version", "publish_allowed"), "stable reproduction observation")
    p.need(type(doc["schema"]) is int and doc["kind"] == "stable-repro-lane-observation"
           and positive(doc["attempt"]) and doc["attempt"] == attempt and doc["candidate"] == identity
           and doc["tree"] == identity["tree"] and doc["source_date_epoch"] == epoch
           and doc["compiler_version"] == release.compiler_version and doc["publish_allowed"] is False,
           "stale or non-stable lane observation")
    p.fields(doc["build"], ("rustc", "cargo", "linker_environment", "image_os", "image_version"), "build environment")
    p.need(doc["build"]["cargo"].startswith(f"cargo {r.PIN} ")
           and bool(doc["build"]["linker_environment"])
           and all(isinstance(doc["build"][k], str) and doc["build"][k] for k in ("image_os", "image_version")),
           "missing pinned Cargo or native environment")
    p.fields(doc["archive"], ("name", "size", "sha256", "members", "python", "zlib"), "archive measurements")
    p.need(all(isinstance(doc["archive"][k], str) and doc["archive"][k] for k in ("python", "zlib")),
           "missing package tool version")
    r.validate_record(doc, variant, lane, identity["commit"], archive_version=release.version)
    prefix = release.asset_name(variant)[:-4]
    vm = "dur.exe" if variant.startswith("Windows-") else "dur"
    p.need(f"{prefix}/{vm}" in doc["archive"]["members"], "stable ZIP is missing measured VM")


def local_lanes(root, attempt):
    expected = {lane_name(variant, lane, attempt): (variant, lane) for variant, lane in PAIRS}
    p.need(root.is_dir() and not root.is_symlink() and {d.name for d in root.iterdir()} == expected.keys(),
           "missing, stale or unexpected stable lane directory")
    records = {}
    for dirname, key in expected.items():
        path = root / dirname
        p.need(path.is_dir() and not path.is_symlink() and {d.name for d in path.iterdir()} == {LANE_FILE},
               "unexpected stable lane artifact contents")
        records[key] = p.parse(p.read(path / LANE_FILE, p.MAX_JSON))
    return records


def aggregate(records, identity, epoch, attempt):
    release = target(identity["version"])
    p.need(positive(attempt) and records.keys() == set(PAIRS), "requires exact eight lanes from this attempt")
    hosts = []
    for variant in sorted(p.HOSTS):
        a, b = (records[(variant, lane)] for lane in ("a", "b"))
        for label, doc in (("a", a), ("b", b)):
            validate_lane(doc, variant, label, attempt, identity, epoch)
        compared = r.compare_pair(a, b)
        p.need(compared["reproducible"], f"{variant}: native build environments or tested ZIP bytes differ")
        hosts.append(compared)
    return {"schema": 1, "kind": "stable-repro-matrix-observations", "candidate": identity, "attempt": attempt,
            "profile": r.profile_for_archive(release.version), "commit": identity["commit"], "all_supported_hosts": True,
            "reproducible": True, "hosts": hosts, "actions_provenance_attested": False, "publish_allowed": False}


def common(parser, *, include_output=True):
    parser.add_argument("--repo", type=Path, default=native.ROOT)
    parser.add_argument("--version", choices=VERSION_CHOICES, default=p.VERSION)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--tree", required=True)
    parser.add_argument("--attempt", required=True, type=int)
    if include_output:
        parser.add_argument("--output", required=True, type=Path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    lane = commands.add_parser("build")
    lane.add_argument("--variant", choices=r.VARIANTS, required=True)
    lane.add_argument("--lane", choices=("a", "b"), required=True)
    compare = commands.add_parser("compare")
    compare.add_argument("--inputs", type=Path, required=True)
    for command in (lane, compare):
        common(command)
    args = parser.parse_args()
    try:
        p.need(positive(args.attempt), "expected positive run attempt")
        identity = matrix.frozen_identity(args.repo, args.commit, args.tree, version=args.version)
        epoch = source_epoch(args.repo, args.commit)
        if args.command == "build":
            build(args, identity, epoch)
        else:
            report = aggregate(local_lanes(args.inputs, args.attempt), identity, epoch, args.attempt)
            r.write_json(args.output, report)
        print(json.dumps({"candidate": identity, "publish_allowed": False}, sort_keys=True))
        return 0
    except (ValueError, KeyError, TypeError, AttributeError, OSError, RuntimeError,
            BadZipFile, zlib.error, subprocess.SubprocessError) as err:
        print(json.dumps({"publish_allowed": False, "error": str(err)}, sort_keys=True), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
