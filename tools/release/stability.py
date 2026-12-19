#!/usr/bin/env python3
"""DUR stable eligibility. This validates recorded evidence, not its authors' claims.

Default: exit 0 for a valid inventory, even if blocked. With --require-stable:
0 = all required gates verified; 1 = valid inventory, but not stable. Any mode:
2 = invalid manifest, missing/mismatched evidence file, or invalid CLI arguments.
Evidence paths are POSIX paths relative to the manifest directory. Use reviewed,
candidate-specific reports; this utility neither signs them nor replaces executing CI.
"""
import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import sys

DEFAULT = Path(__file__).resolve().parents[2] / "docs" / "stability-gates.json"
TARGET = "1.4.1"
MAX_MANIFEST = 131072
MAX_EVIDENCE = 16 * 1024 * 1024
# Fixed policy: deleting or renaming an unmet criterion in the inventory never waives it.
REQUIRED = {
    "language.spec-conformance": (
        "Freeze the stable language grammar and semantics; run the versioned compile-pass/compile-fail corpus for every normative grammar and semantic rule."),
    "language.ownership-borrowing": (
        "Enforce moves, shared and exclusive loans, lifetime/escape rules, join states and exactly-once drops; pass positive and negative ownership tests."),
    "language.traits-generics": (
        "Check user-defined generic functions and types, explicit trait implementations, bounds and coherence rules, including rejection tests."),
    "language.algebraic-types": (
        "Verify user-defined tagged enums, generic Option and Result, exhaustive matches, payload types and error propagation against the stable spec."),
    "language.modules-visibility-packages": (
        "Verify module namespaces, private-by-default exports, name resolution, supported package formats and reproducible dependency resolution."),
    "language.effects-profiles": (
        "Verify transitive effects, capability checks, secure/deterministic profile exclusions and trusted system boundaries using accepted and rejected examples."),
    "compiler.verified-ir": (
        "Verify typed IR invariants and transformation equivalence, including malformed IR rejection and interpreter/backend comparison."),
    "compiler.native-abi": (
        "Publish versioned data layout, linkage, calling convention and FFI boundary contracts; verify them on each claimed native target."),
    "compiler.deterministic-vm": (
        "Verify canonical bytecode, instruction/stack typing, validated control flow, checked operations, deterministic fuel, transaction rollback and host allowlisting."),
    "stdlib.portability": (
        "Publish and run a portable standard library compatibility suite for collections, codecs, I/O, storage, networking and established cryptographic libraries; specify platform exceptions."),
    "tooling.compatibility": (
        "Verify compiler/tool versions, diagnostics, project loading, compatibility/migrations and end-user build/run instructions on clean installations."),
    "release.host-matrix": (
        "Run build, test, install, example compile/run and ZIP extraction on clean macOS ARM64, macOS x86_64, Windows x64 and Linux x64 hosts for this candidate."),
    "release.reproducibility": (
        "Run independent clean builds from identical pinned source and toolchain per target; compare distributable hashes and document provenance."),
    "safety.resource-limits": (
        "Specify and verify parser, verifier and runtime limits, capability restrictions and error behavior; run fuzz, regression and differential suites."),
    "safety.independent-review": (
        "Record completed independent review for the release candidate, including dependency inventory, trusted boundaries, resolved blocking findings and residual limitations."),
}


CANDIDATES = {
    TARGET: (DEFAULT, REQUIRED),
    "2.1.4": (
        DEFAULT.with_name("stability-gates-2.1.4.json"),
        {
            **REQUIRED,
            "compiler.performance-regression": (
                "Publish a baseline and justified regression budgets on fixed runners for "
                "clean and incremental builds, peak memory, executable size and representative workload performance."),
            "ecosystem.reference-projects": (
                "Build and test representative projects with the shipped tools and locked dependencies; "
                "distinguish supported profiles and targets from experimental demos."),
        },
    ),
}


# A version bump must not waive any 2.1.4 criterion.
CANDIDATES["2.1.5"] = (DEFAULT.with_name("stability-gates-2.1.5.json"),
                       dict(CANDIDATES["2.1.4"][1]))


class Invalid(ValueError):
    """Malformed policy document or unverifiable evidence declaration."""


def need(test, message):
    if not test:
        raise Invalid(message)


def object_pairs(pairs):
    result = {}
    for key, value in pairs:
        need(key not in result, "duplicate JSON key: " + ascii(key))
        result[key] = value
    return result


def reject_constant(token):
    raise Invalid("unsupported JSON constant: " + token)


def fields(obj, names, context):
    need(type(obj) is dict and set(obj) == set(names),
         context + " must contain exactly: " + ", ".join(sorted(names)))


def clean_text(value):
    return (type(value) is str and 0 < len(value) <= 8192 and bool(value.strip())
            and all(c.isprintable() for c in value))


def evidence_record(record, root, context):
    fields(record, ("path", "sha256"), context)
    name = record["path"]
    need(clean_text(name) and len(name) <= 512 and "\\" not in name
         and ":" not in name and not name.startswith("/")
         and all(part not in ("", ".", "..") for part in name.split("/")),
         context + ": expected a normalized relative POSIX path")
    digest = record["sha256"]
    need(type(digest) is str and re.fullmatch(r"[a-f0-9]{64}", digest),
         context + ": expected a lowercase SHA-256 digest")
    source = (root / PurePosixPath(name)).resolve(strict=True)
    need(root in source.parents and source.is_file(),
         context + ": evidence is not a regular file inside the manifest directory")
    size = source.stat().st_size
    need(0 < size <= MAX_EVIDENCE, context + ": empty or oversized evidence report")
    # Also bound the actual read in case the report changes after stat.
    with source.open("rb") as stream:
        data = stream.read(MAX_EVIDENCE + 1)
    need(0 < len(data) <= MAX_EVIDENCE and hashlib.sha256(data).hexdigest() == digest,
         context + ": evidence has changed or is empty")
    return name


def read_manifest(path, target=TARGET):
    _, required = CANDIDATES[target]
    with path.open("rb") as stream:
        raw = stream.read(MAX_MANIFEST + 1)
    need(len(raw) <= MAX_MANIFEST, "manifest is too large")
    obj = json.loads(raw.decode("utf-8"), object_pairs_hook=object_pairs,
                     parse_constant=reject_constant)
    fields(obj, ("schema_version", "target", "gates"), "manifest")
    need(type(obj["schema_version"]) is int and obj["schema_version"] == 1,
         "unsupported manifest schema_version")
    need(obj["target"] == target, "expected stable target " + target)
    gates = obj["gates"]
    need(type(gates) is list and len(gates) == len(required),
         "expected the complete set of %d required gates" % len(required))
    root = path.resolve(strict=True).parent
    by_id = {}
    for gate in gates:
        fields(gate, ("id", "status", "reason", "evidence"), "gate")
        key = gate["id"]
        need(type(key) is str and key in required, "unknown or malformed gate id")
        need(key not in by_id, "duplicate gate id: " + key)
        status = gate["status"]
        need(status in ("blocked", "verified"), key + ": unknown status")
        need(clean_text(gate["reason"]), key + ": missing or invalid reason")
        records = gate["evidence"]
        need(type(records) is list and len(records) <= 32, key + ": invalid evidence list")
        need(status != "verified" or records, key + ": verified status requires evidence")
        paths = set()
        for index, record in enumerate(records):
            name = evidence_record(record, root, "%s.evidence[%d]" % (key, index))
            need(name not in paths, key + ": duplicate evidence path")
            paths.add(name)
        by_id[key] = dict(gate, criterion=required[key])
    need(set(by_id) == set(required), "missing required gate")
    return [by_id[key] for key in required]


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--candidate", choices=CANDIDATES, default=TARGET)
    cli.add_argument("--manifest", type=Path)
    cli.add_argument("--json", action="store_true", help="emit a machine-readable report")
    cli.add_argument("--require-stable", action="store_true", help="exit 1 for a blocked target")
    options = cli.parse_args(argv)
    try:
        default, _ = CANDIDATES[options.candidate]
        gates = read_manifest(options.manifest or default, options.candidate)
    except (ValueError, OSError, RecursionError, RuntimeError) as exc:
        # Keep structured output valid even for malformed inputs and I/O failures.
        if options.json:
            print(json.dumps({"valid": False, "stable": False, "error": str(exc)}))
        else:
            print("invalid stability inventory:", str(exc), file=sys.stderr)
        return 2
    blocked = [g["id"] for g in gates if g["status"] == "blocked"]
    if options.json:
        print(json.dumps({"valid": True, "target": options.candidate, "stable": not blocked,
                          "verified": len(gates) - len(blocked),
                          "required": len(gates), "blocked": blocked, "gates": gates}))
    else:
        print("DUR %s: %s (%d/%d gates verified)" %
              (options.candidate, "BLOCKED" if blocked else "VERIFIED", len(gates)-len(blocked), len(gates)))
        for g in gates:
            print("  %-8s %-35s %s" % (g["status"], g["id"], g["reason"]))
    return int(bool(blocked) and options.require_stable)


if __name__ == "__main__":
    sys.exit(main())
