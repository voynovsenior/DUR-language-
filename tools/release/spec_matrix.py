#!/usr/bin/env python3
"""Verify the documented DUR Next 1.4.1-dev checker subset against pinned draft specs.

Exit 0: all selected cases match. Exit 1: a case regressed, or --require-complete
was requested and the normative drafts are not fully verified. Exit 2: invalid
inventory, wrong compiler version, or an infrastructure error before running cases.
Successful rejections confirm preview boundaries, not implementation of missing features.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
MANIFEST = ROOT / "docs" / "spec-matrix-1.4.1.json"
TARGET = "DUR Next 1.4.1-dev"
PATHS = ("specifications/LANGUAGE.md", "specifications/COMPILER.md",
         "specifications/SECURITY-MODEL.md")
# Fixed coverage policy for this development snapshot. Editing the inventory
# cannot drop a normative area, turn unsupported syntax into a feature, or claim completeness.
POLICY = {
    "lexical-rules": ("partial", "specifications/LANGUAGE.md", {
        "line-comment-decimal": "accept",
        "unterminated-string": "reject",
    }),
    "types": ("partial", "specifications/LANGUAGE.md", {
        "finite-scalar-types": "accept",
        "no-implicit-conversion": "reject",
        "mixed-array-elements": "reject",
    }),
    "declarations": ("partial", "specifications/LANGUAGE.md", {
        "mutable-binding": "accept",
        "immutable-binding": "reject",
        "duplicate-binding": "reject",
    }),
    "expressions": ("partial", "specifications/LANGUAGE.md", {
        "index-fixed-array": "accept",
        "boolean-index": "reject",
    }),
    "control-flow": ("partial", "specifications/LANGUAGE.md", {
        "both-branches-return": "accept",
        "non-bool-condition": "reject",
        "missing-return-path": "reject",
    }),
    "functions-and-data": ("partial", "specifications/LANGUAGE.md", {
        "scalar-marker-bound": "accept",
        "no-marker-implementation": "reject",
        "duplicate-marker-impl": "reject",
        "no-mixed-type-parameter": "reject",
        "method-trait-not-supported": "reject",
    }),
    "ownership-and-errors": ("partial", "specifications/LANGUAGE.md", {
    }),
    "concurrency-and-effects": ("planned", "specifications/LANGUAGE.md", {
    }),
    "profiles": ("unverified", "specifications/LANGUAGE.md", {
    }),
    "keywords": ("partial", "specifications/LANGUAGE.md", {
        "reserved-return-as-binding": "reject",
    }),
    "library-roadmap": ("partial", "specifications/LANGUAGE.md", {
        "bounded-byte-codec-surface": "accept",
        "selected-typed-conversion": "accept",
    }),
    "local-packaging": ("partial", "specifications/LANGUAGE.md", {
        "local-dotted-import": "accept",
        "missing-local-module": "reject",
        "wrong-module-header": "reject",
        "valid-local-manifest": "accept",
        "malformed-local-manifest": "reject",
    }),
    "compiler-native": ("partial", "specifications/COMPILER.md", {
    }),
    "compiler-dvm": ("unverified", "specifications/COMPILER.md", {
    }),
    "security-and-memory": ("unverified", "specifications/SECURITY-MODEL.md", {
    }),
}
NEGATIVE = ("reject",)
EXTERNAL = {"ownership-and-errors": ("tests/ownership141.rs", "tests/readiness14.rs")}


class Invalid(ValueError):
    """Invalid specification matrix or incompatible checker."""


def need(test, message):
    if not test:
        raise Invalid(message)


def object_pairs(pairs):
    obj = {}
    for key, value in pairs:
        need(key not in obj, "duplicate JSON key: " + ascii(key))
        obj[key] = value
    return obj


def reject_constant(token):
    raise Invalid("unsupported JSON constant: " + token)


def parse(text):
    return json.loads(text, object_pairs_hook=object_pairs, parse_constant=reject_constant)


def fields(obj, names, context):
    need(type(obj) is dict and set(obj) == set(names),
         context + " must contain exactly " + ", ".join(sorted(names)))


def valid_string(value, limit, multiline=False):
    return (type(value) is str and 0 < len(value) <= limit and value.strip()
            and all(c.isprintable() or (multiline and c in "\r\n\t") for c in value))


def read_bounded(path, limit):
    with path.open("rb") as stream:
        raw = stream.read(limit + 1)
    need(len(raw) <= limit, "oversized input: " + str(path))
    return raw


def validate_case(case, expected, seen, group):
    fields(case, ("id", "entry", "outcome", "diagnostic_contains_any", "files"), group)
    key = case["id"]
    need(type(key) is str and key in expected and key not in seen,
         group + ": unknown or duplicate case ID")
    need(case["outcome"] == expected[key], key + ": changed expected outcome")
    seen.add(key)
    entry, files, diagnostics = case["entry"], case["files"], case["diagnostic_contains_any"]
    need(entry in ("source", "package"), key + ": unsupported checker entry")
    need(type(diagnostics) is list and len(diagnostics) <= 8
         and all(valid_string(s, 80) for s in diagnostics)
         and bool(diagnostics) == (expected[key] in NEGATIVE),
         key + ": invalid diagnostic hints")
    need(type(files) is dict and 1 <= len(files) <= 8 and "main.dur" in files
         and ("dur.project" in files) == (entry == "package"), key + ": invalid fixture file list")
    folded = set()
    for name, source in files.items():
        # No dot segments, drives, absolute paths, shell metacharacters, or symlinks.
        normalized = name.casefold()
        need(len(name) <= 150 and normalized not in folded and (
            name == "dur.project"
            or re.fullmatch(r"(?:[a-z][a-z0-9_]{0,40}/)*[a-z][a-z0-9_]{0,40}\.dur", name)),
            key + ": invalid or duplicate fixture path")
        # Reject the Windows reserved filenames and dirnames on all platforms.
        reserved = {"con", "prn", "aux", "nul"} | {
            f"{prefix}{n}" for prefix in ("com", "lpt") for n in range(1, 10)}
        need(not any(part.split(".")[0] in reserved for part in normalized.split("/")),
             key + ": reserved fixture path")
        need(valid_string(source, 4096, multiline=True), key + ": invalid fixture contents")
        folded.add(normalized)


def matrix(path, spec_root):
    obj = parse(read_bounded(path, 256 * 1024).decode("utf-8"))
    fields(obj, ("schema_version", "target", "spec_sha256", "groups"), "matrix")
    need(type(obj["schema_version"]) is int and obj["schema_version"] == 1, "unknown schema")
    need(obj["target"] == TARGET, "wrong target")
    fields(obj["spec_sha256"], PATHS, "spec_sha256")
    for name in PATHS:
        wanted = obj["spec_sha256"][name]
        need(type(wanted) is str and re.fullmatch(r"[a-f0-9]{64}", wanted),
             "invalid draft SHA-256 for " + name)
        # Work with Git's CRLF checkout conversion as well as native LF.
        raw = read_bounded(spec_root / name, 1024 * 1024).replace(b"\r\n", b"\n")
        need(hashlib.sha256(raw).hexdigest() == wanted, "pinned draft changed: " + name)
    groups = obj["groups"]
    need(type(groups) is list and len(groups) == len(POLICY), "missing or extra normative groups")
    seen = set()
    for g in groups:
        fields(g, ("id", "coverage", "spec", "gap", "external_tests", "cases"), "group")
        key = g["id"]
        need(type(key) is str and key in POLICY and key not in seen, "unknown or duplicate group")
        grade, spec, expected = POLICY[key]
        seen.add(key)
        need(g["coverage"] == grade and g["spec"] == spec and valid_string(g["gap"], 2048),
             key + ": invalid draft link, coverage or gap")
        need(g["external_tests"] == list(EXTERNAL.get(key, ())), key + ": invalid external tests")
        for candidate in g["external_tests"]:
            need((spec_root / candidate).is_file(), key + ": missing referenced test " + candidate)
        cases = g["cases"]
        need(type(cases) is list and len(cases) == len(expected), key + ": missing or extra cases")
        checked = set()
        for case in cases:
            validate_case(case, expected, checked, key)
    return groups


def command(tool, args, cwd, env):
    return subprocess.run([str(tool), *args], cwd=cwd, env=env, encoding="utf-8",
                          capture_output=True, timeout=30, check=False)


DIAGNOSTIC_CODES = {
    "project": "DUR-E-PROJECT",
    "load": "DUR-E-LOAD",
    "type": "DUR-E-TYPE",
    "ownership": "DUR-E-OWNERSHIP",
    "profile": "DUR-E-PROFILE",
}


def validate_diagnostic_fields(report, require_stage=None):
    need(type(report) is dict, "checker diagnostic must be an object")
    if set(report) == {"severity", "message"} and require_stage is None:
        return
    primary = "primary" in report
    related = "related" in report
    base = ("severity", "message", "stage", "code")
    need(not related or primary, "related location requires a primary location")
    fields(report, base + (("primary",) if primary else ()) + (("related",) if related else ()),
           "checker diagnostic")
    stage = report["stage"]
    need(type(stage) is str and stage in DIAGNOSTIC_CODES
         and DIAGNOSTIC_CODES[stage] == report["code"], "checker diagnostic stage/code disagree")
    need(require_stage is None or require_stage == stage,
         f"expected checker diagnostic stage {require_stage}, got {stage}")
    if related:
        need(stage == "ownership" and type(report["message"]) is str
             and re.search(r"\bDUR-O00[126]:", report["message"]) is not None,
             "paired locations require a known ownership cause")
    elif primary:
        need(stage in ("load", "type"), "a single location requires a load or type diagnostic")
    locations = ("primary", "related") if related else ("primary",) if primary else ()
    for key in locations:
        span = report[key]
        fields(span, ("file", "start", "end"), key + " location")
        source, start, end = span["file"], span["start"], span["end"]
        need(type(source) is str and source.endswith(".dur")
             and "\\" not in source and ":" not in source and source.isprintable()
             and all(part not in ("", ".", "..") for part in source.split("/")),
             "diagnostic location must be project-relative DUR source")
        need(type(start) is int and type(end) is int and 0 <= start <= end <= 65536
             and (end - start <= 4 if stage == "load" else start < end),
             "invalid UTF-8 byte range")
    if related:
        need(report["primary"]["file"] == report["related"]["file"],
             "ownership locations must identify the same source file")


def case_result(tool, root, env, case):
    path = root / case["id"]
    path.mkdir()
    for name, text in case["files"].items():
        fixture = path / name
        fixture.parent.mkdir(exist_ok=True, parents=True)
        fixture.write_bytes(text.encode("utf-8"))
    args = (["check-json", "main.dur"] if case["entry"] == "source"
            else ["package", "check-json", "."])
    try:
        out = command(tool, args, path, env)
        r = parse(out.stdout)
        fields(r, ("ok", "diagnostic"), "checker result")
        need(not out.stderr, "unexpected standard error")
        if case["outcome"] == "accept":
            need(out.returncode == 0 and r["ok"] is True and r["diagnostic"] is None,
                 "expected accepted; got " + str(r["diagnostic"])[:800])
        else:
            need(out.returncode == 1 and r["ok"] is False, "expected ordinary checker rejection")
            why = r["diagnostic"]
            validate_diagnostic_fields(why)
            message = why["message"]
            need(why["severity"] == "error" and type(message) is str
                 and any(hint.casefold() in message.casefold()
                         for hint in case["diagnostic_contains_any"]),
                 "rejected for an unexpected reason: " + str(message)[:800])
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        return {"id": case["id"], "expected": case["outcome"], "passed": False, "error": str(exc)}
    return {"id": case["id"], "expected": case["outcome"], "passed": True}


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--compiler", required=True, type=Path)
    cli.add_argument("--matrix", type=Path, default=MANIFEST)
    cli.add_argument("--spec-root", type=Path, default=ROOT)
    cli.add_argument("--json", action="store_true")
    cli.add_argument("--require-complete", action="store_true")
    opt = cli.parse_args(argv)
    try:
        groups = matrix(opt.matrix, opt.spec_root)
        tool = opt.compiler.resolve(strict=True)
        need(tool.is_file(), "compiler must be a file")
        env = os.environ.copy()
        for key in ("DUR_NET_ADDR", "DUR_STORAGE_ROOT"):
            env.pop(key, None)
        with tempfile.TemporaryDirectory(prefix="dur141-spec-") as temp:
            root = Path(temp)
            version = command(tool, ["--version"], root, env)
            need(version.returncode == 0 and not version.stderr and version.stdout.strip() == TARGET,
                 "expected compiler version " + TARGET)
            for g in groups:
                folder = root / g["id"]
                folder.mkdir()
                g["results"] = [case_result(tool, folder, env, c) for c in g.pop("cases")]
    except (ValueError, OSError, RecursionError, RuntimeError, subprocess.SubprocessError) as exc:
        if opt.json:
            print(json.dumps({"valid": False, "complete": False, "error": str(exc)}))
        else:
            print("invalid specification check:", exc, file=sys.stderr)
        return 2
    tested = [c for g in groups for c in g["results"]]
    failures = sum(not c["passed"] for c in tested)
    complete = not failures and all(g["coverage"] == "complete" for g in groups)
    if opt.json:
        print(json.dumps({"valid": True, "target": TARGET, "complete": complete,
                          "cases": len(tested), "passed": len(tested) - failures,
                          "failed": failures, "groups": groups}))
    else:
        print(f"{TARGET}: {len(tested) - failures}/{len(tested)} checker cases passed; "
              f"full draft conformance: {'verified' if complete else 'not verified'}")
        for g in groups:
            print(f"  {g['id']} [{g['coverage']}], {len(g['results'])} cases: {g['gap']}")
            for case in g["results"]:
                if not case["passed"]:
                    print(f"    FAIL {case['id']}: {case['error']}")
    return int(bool(failures) or (opt.require_complete and not complete))


if __name__ == "__main__":
    sys.exit(main())
