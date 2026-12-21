#!/usr/bin/env python3
"""Execute the full tracked DUR 2.1.5 stable conformance inventory; never publish."""
import argparse
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import sys
import tempfile
from zipfile import BadZipFile
from zlib import error as ZlibError

import preflight214 as p
import repro214 as r
import spec_matrix as checker

ROOT = Path(__file__).resolve().parents[2]
VERSION = "2.1.5"
CLI_VERSION = "DUR Next " + VERSION
NORMATIVE = "docs/specification/DUR-2.1.5-stable-rules.json"
FIXTURES = "docs/specification/DUR-2.1.5-stable-cases.json"
WORKFLOW = ".github/workflows/2.1.5-stable-spec.yml"
JOB = "Execute exact stable specification"
OBSERVATION = "spec-observation.json"
RUST_HOST = r.VARIANTS["Linux-x64"]
BASE_OPERATIONS = frozenset(("check-accept", "check-reject", "native-run", "host-runtime"))
PROFILE_OPERATIONS = frozenset(("profile-accept", "profile-reject"))
OPERATIONS = BASE_OPERATIONS | PROFILE_OPERATIONS
MAX_CASES = 4096
MAX_OUTPUT = 65536
ERRORS = (ValueError, KeyError, TypeError, AttributeError, OSError, RuntimeError,
          BadZipFile, ZlibError, subprocess.SubprocessError)


def positive(value):
    return type(value) is int and value > 0


def artifact_name(attempt):
    return f"stable-spec-attempt-{attempt}"


def operations_for(doc):
    p.fields(doc, ("schema", "version", "rules"), "normative inventory")
    rules = doc["rules"]
    p.need(type(doc["schema"]) is int and doc["schema"] == 1 and doc["version"] == VERSION
           and type(rules) is dict and 0 < len(rules) <= MAX_CASES, "invalid stable rule inventory")
    coverage = set()
    for rule, ops in rules.items():
        p.need(bool(re.fullmatch(r"DUR-[A-Z0-9][A-Z0-9-]{0,95}", rule)) and type(ops) is list
               and ops and all(type(o) is str and o in OPERATIONS for o in ops)
               and len(set(ops)) == len(ops), f"invalid stable rule or operations: {rule}")
        coverage.update((rule, op) for op in ops)
    p.need(BASE_OPERATIONS <= {op for _, op in coverage}, "requires positive, negative, native and host tests")
    return coverage


def contents(data):
    if type(data) is str:
        raw = data.encode("utf-8")
    else:
        p.fields(data, ("hex",), "fixture byte encoding")
        hexdata = data["hex"]
        p.need(type(hexdata) is str and len(hexdata) <= 2 * p.MAX_JSON
               and re.fullmatch(r"(?:[a-f0-9]{2})*", hexdata) is not None, "invalid fixture byte encoding")
        raw = bytes.fromhex(hexdata)
    p.need(len(raw) <= p.MAX_JSON, "fixture exceeds byte limit")
    return raw


def validate_files(files, entry, ident):
    p.need(entry in ("source", "package") and type(files) is dict and 1 <= len(files) <= 512
           and "main.dur" in files and ("dur.project" in files) == (entry == "package"),
           f"{ident}: invalid entry or fixture file list")
    reserved = {"con", "prn", "aux", "nul"} | {f"{p}{i}" for p in ("com", "lpt") for i in range(1, 10)}
    for name, data in files.items():
        p.need(name == "dur.project" or (len(name) <= 150 and
               re.fullmatch(r"(?:[a-z][a-z0-9_]*/)*[a-z][a-z0-9_]*\.dur", name) is not None
               and not any(part.split(".")[0] in reserved for part in name.split("/"))),
               f"{ident}: unsafe fixture file path")
        contents(data)


def validate_rejection_location_expectations(expected, files, ident):
    location_keys = tuple(key for key in ("primary", "related") if key in expected)
    p.fields(expected, ("stage", "message", *location_keys), f"{ident}: expected rejection")
    p.need("related" not in expected or type(expected.get("primary")) is dict,
           f"{ident}: related expectation requires an explicit primary location")
    spans = {key: expected[key] for key in location_keys if expected[key] is not None}
    stage, message = expected["stage"], expected["message"]
    checker.validate_diagnostic_fields({"severity": "error", "stage": stage,
                                        "code": checker.DIAGNOSTIC_CODES.get(stage),
                                        "message": message, **spans}, stage)
    for key, span in spans.items():
        name = span["file"]
        p.need(name in files and span["end"] <= len(contents(files[name])),
               f"{ident}: expected {key} location is outside tracked fixture bytes")


def validate_fixture_cases(doc, required):
    p.fields(doc, ("schema", "version", "cases"), "stable fixture inventory")
    cases = doc["cases"]
    p.need(type(doc["schema"]) is int and doc["schema"] == 1 and doc["version"] == VERSION
           and type(cases) is list and 0 < len(cases) <= MAX_CASES, "invalid stable fixture inventory")
    ids, observed = set(), set()
    for case in cases:
        fields = ("id", "rule", "operation", "entry", "files", "expected")
        if type(case) is dict and "argv" in case:
            fields += ("argv",)
        p.fields(case, fields, "stable fixture")
        ident, rule, operation = (case[k] for k in ("id", "rule", "operation"))
        p.need(type(ident) is str and bool(re.fullmatch(r"[a-z0-9][a-z0-9._-]{0,95}", ident))
               and ident not in ids, "invalid or duplicate stable fixture ID")
        p.need(type(rule) is str and type(operation) is str and (rule, operation) in required,
               f"{ident}: unexpected stable rule/operation")
        if "argv" in case:
            argv = case["argv"]
            p.need(operation == "host-runtime" and type(argv) is list and len(argv) <= 65
                   and all(type(arg) is str and "\0" not in arg for arg in argv)
                   and sum(len(arg.encode("utf-8")) for arg in argv) <= 8192,
                   f"{ident}: invalid hosted fixture argv")
        ids.add(ident)
        observed.add((rule, operation))
        entry, files, expected = (case[k] for k in ("entry", "files", "expected"))
        validate_files(files, entry, ident)
        if operation in ("check-accept", "profile-accept"):
            p.need(expected is None, f"{ident}: accepted check must have no diagnostic")
        elif operation in ("check-reject", "profile-reject"):
            p.need(type(expected) is dict, f"{ident}: expected rejection must be an object")
            p.need(type(expected.get("stage")) is str and expected["stage"] in checker.DIAGNOSTIC_CODES
                   and checker.valid_string(expected.get("message"), 4096)
                   and not re.search(r"usage:|toolchain not installed|could not start host", expected["message"], re.I),
                   f"{ident}: requires an exact semantic rejection, not an infrastructure error")
            validate_rejection_location_expectations(expected, files, ident)
            if operation == "profile-reject":
                p.need(expected["stage"] == "profile"
                       and expected["message"].startswith("deterministic profile: "),
                       f"{ident}: requires an exact deterministic profile rejection")
        else:
            p.fields(expected, ("exit", "stdout", "stderr"), f"{ident}: expected execution")
            p.need(type(expected["exit"]) is int and expected["exit"] in (0, 1)
                   and all(type(expected[k]) is str and len(expected[k].encode("utf-8")) <= 4096
                           for k in ("stdout", "stderr"))
                   and (not expected["stderr"] if expected["exit"] == 0 else bool(expected["stderr"])),
                   f"{ident}: invalid runtime observation")
    p.need(observed == required, "one or more mandatory stable rule/operation pairs lack tracked fixtures")
    return cases


def require_rule_outcomes(cases):
    """Stable-only: do not infer scope coverage from aggregate operation counts."""
    outcomes = {}
    for case in cases:
        op = case["operation"]
        positive = (op in ("check-accept", "profile-accept") or
                    (op in ("native-run", "host-runtime") and case["expected"]["exit"] == 0))
        outcomes.setdefault(case["rule"], set()).add(positive)
    missing = {label: sorted(rule for rule, seen in outcomes.items() if polarity not in seen)
               for polarity, label in ((True, "accepted"), (False, "rejected or trapped"))}
    for label, rules in missing.items():
        article = "an" if label == "accepted" else "a"
        p.need(not rules, f"stable rules missing {article} {label} witness ({len(rules)}): "
               + ", ".join(rules[:8]))


def tracked(repo, commit, tree):
    p.need(p.sha(commit, 40) and p.sha(tree, 40), "use exact 40-character commit and tree IDs")
    p.need(p.git(repo, "rev-parse", "--verify", commit + "^{commit}").decode().strip() == commit
           and p.git(repo, "rev-parse", "--verify", commit + "^{tree}").decode().strip() == tree,
           "candidate commit/tree mismatch")
    try:
        frozen = p.blob(repo, commit, NORMATIVE)
    except ValueError as err:
        raise ValueError(f"{NORMATIVE}: frozen stable rule inventory is absent or unreadable") from err
    normative = p.parse(frozen)
    required = operations_for(normative)
    p.need(PROFILE_OPERATIONS <= {op for _, op in required},
           "requires explicit acceptance and rejection of the deterministic profile")
    try:
        raw = p.blob(repo, commit, FIXTURES)
    except ValueError as err:
        raise ValueError(f"{FIXTURES}: corresponding tracked executable case inventory is required") from err
    cases = validate_fixture_cases(p.parse(raw), required)
    require_rule_outcomes(cases)
    identity = {"repository": p.REPO, "version": VERSION, "commit": commit, "tree": tree,
                "normative_sha256": p.digest(frozen)}
    return identity, normative, {"fixtures_sha256": p.digest(raw), "cases": cases}


def result_list(info):
    return [{"id": c["id"], "rule": c["rule"], "operation": c["operation"], "passed": True}
            for c in info["cases"]]


def exact_results(rows, info):
    wanted = result_list(info)
    p.need(type(rows) is list and len(rows) == len(wanted), "missing or extra stable results")
    p.need(all(type(row) is dict and row.get("passed") is True for row in rows) and rows == wanted,
           "stable result IDs, operations, order or pass status disagree with tracked fixtures")


def run(argv, folder, env, *, timeout=90):
    task = subprocess.run([str(x) for x in argv], cwd=folder, env=env, stdin=subprocess.DEVNULL,
                          capture_output=True, timeout=timeout, check=False)
    p.need(len(task.stdout) <= MAX_OUTPUT and len(task.stderr) <= MAX_OUTPUT,
           "compiler subprocess output exceeded evidence bounds")
    return task


def case_command(compiler, case, op, *extra):
    if case["entry"] == "source":
        return [compiler, op, *extra, "main.dur"]
    return [compiler, "package", op, *extra, "."]


def candidate_binary(folder, profile):
    suffix = ".exe" if os.name == "nt" else ""
    return folder / ("candidate-" + profile + suffix)


def stage_case(case, folder):
    folder.mkdir()
    for name, text in case["files"].items():
        target = folder / p.relative(name)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(contents(text))


def check_runtime_lowering(compiler, case, folder, env):
    export = folder / "observed-rust"
    exported = run(case_command(compiler, case, "export-rust") + [export], folder, env)
    p.need(exported.returncode == 0, "could not independently identify host-runtime lowering")
    generated = p.read(export / "src" / "main.rs", 2 * 1024 * 1024)
    needs_host = b"\nmod dur_host {\n" in generated
    p.need(needs_host == (case["operation"] == "host-runtime"),
           "case did not use its declared native/host runtime")


def check_native_outcome(binary, folder, env, profile, expected, argv=()):
    p.need(binary.is_file() and not binary.is_symlink(),
           f"{profile}: candidate case could not build")
    out = run([binary, *argv], folder, env, timeout=15)
    actual = {"exit": out.returncode, "stdout": out.stdout.decode("utf-8"), "stderr": out.stderr.decode("utf-8")}
    p.need(actual == expected, f"{profile}: execution outcome differs from the frozen fixture")


def run_case(compiler, case, folder, env, empty):
    stage_case(case, folder)
    operation, expected = case["operation"], case["expected"]
    if operation.startswith("check-") or operation in PROFILE_OPERATIONS:
        sandbox = {**env, "PATH": str(empty), "CARGO": str(empty / "cargo"), "RUSTC": str(empty / "rustc")}
        if operation in PROFILE_OPERATIONS:
            ordinary = run(case_command(compiler, case, "check-json"), folder, sandbox)
            ordinary_report = p.parse(ordinary.stdout) if ordinary.returncode == 0 and not ordinary.stderr else None
            p.need(type(ordinary_report) is dict and set(ordinary_report) == {"ok", "diagnostic"}
                   and ordinary_report["ok"] is True and ordinary_report["diagnostic"] is None,
                   "profile evidence must pass the ordinary checker before comparison")
        command = "check-deterministic-json" if operation in PROFILE_OPERATIONS else "check-json"
        out = run(case_command(compiler, case, command), folder, sandbox)
        p.need(not out.stderr, "unexpected checker stderr")
        report = p.parse(out.stdout)
        p.fields(report, ("ok", "diagnostic"), "checker result")
        if expected is None:
            p.need(out.returncode == 0 and report["ok"] is True and report["diagnostic"] is None,
                   "expected a successful toolchain-free check")
            return
        why = report["diagnostic"]
        checker.validate_diagnostic_fields(why, expected["stage"])
        p.need(out.returncode == 1 and report["ok"] is False and why["severity"] == "error"
               and type(why["message"]) is str and why["message"].replace("\\", "/") == expected["message"],
               "wrong rejection type or message")
        for key in ("primary", "related"):
            if key in expected:
                wanted = expected[key]
                p.need((key not in why) if wanted is None else why.get(key) == wanted,
                       f"wrong rejection {key} location")
        return
    check_runtime_lowering(compiler, case, folder, env)
    for profile in (["debug", "speed"] if operation == "native-run" else ["debug"]):
        binary = candidate_binary(folder, profile)
        built = run(case_command(compiler, case, "build", "--profile", profile) + [binary],
                    folder, env, timeout=300)
        p.need(built.returncode == 0, f"{profile}: candidate case could not build")
        check_native_outcome(binary, folder, env, profile, expected, case.get("argv", ()))


HOST_OBSERVATION_BATCH = 16


def observe_source_host_batch(compiler, cases, root, env):
    staged = []
    for case in cases:
        folder = root / case["id"]
        try:
            stage_case(case, folder)
            check_runtime_lowering(compiler, case, folder, env)
        except (ValueError, OSError, subprocess.SubprocessError) as err:
            raise ValueError(f"{case['id']}: {err}") from err
        staged.append((case, folder, candidate_binary(folder, "debug")))
    command = [compiler, "build-batch", "--profile", "debug"]
    for _, folder, binary in staged:
        command.extend((folder / "main.dur", binary))
    built = run(command, root, env, timeout=600)
    if built.returncode != 0:
        # CLI failures identify the one-based item when available. Preserve
        # exact case names for diagnostics without trusting any partial output.
        detail = built.stderr.decode("utf-8", errors="replace")
        item = re.search(r"build-batch item ([1-9][0-9]{0,2}):", detail)
        number = int(item[1]) if item else 0
        label = (cases[number - 1]["id"] if 1 <= number <= len(cases)
                 else f"{cases[0]['id']} … {cases[-1]['id']}")
        raise ValueError(f"{label}: hosted debug batch could not build")
    for case, folder, binary in staged:
        try:
            check_native_outcome(binary, folder, env, "debug", case["expected"], case.get("argv", ()))
        except (ValueError, OSError, subprocess.SubprocessError) as err:
            raise ValueError(f"{case['id']}: {err}") from err


def execute(compiler, info, folder, env, *, batch_host=False):
    empty = folder / "no-toolchain"
    empty.mkdir()
    root = folder / "cases"
    root.mkdir()
    ids = set()
    hosted = []
    for case in info["cases"]:
        if batch_host and case["operation"] == "host-runtime" and case["entry"] == "source":
            hosted.append(case)
            continue
        try:
            run_case(compiler, case, root / case["id"], env, empty)
        except (ValueError, OSError, subprocess.SubprocessError) as err:
            raise ValueError(f"{case['id']}: {err}") from err
        ids.add(case["id"])
    for start in range(0, len(hosted), HOST_OBSERVATION_BATCH):
        cases = hosted[start:start + HOST_OBSERVATION_BATCH]
        observe_source_host_batch(compiler, cases, root, env)
        ids.update(case["id"] for case in cases)
    observed = [row for row in result_list(info) if row["id"] in ids]
    exact_results(observed, info)
    return observed


def clean_checkout(repo, identity):
    p.need(p.git(repo, "rev-parse", "HEAD").decode().strip() == identity["commit"]
           and not p.git(repo, "status", "--porcelain", "--untracked-files=no").strip(),
           "checkout is not the selected tracked clean candidate")


def observe(args, identity, info):
    clean_checkout(args.repo, identity)
    p.need(platform.system() == "Linux" and platform.machine() == "x86_64", "requires native Linux x64")
    p.need(positive(args.attempt) and not os.path.lexists(args.output), "invalid attempt or existing output")
    rustc = Path(r.cmd(["rustup", "which", "--toolchain", r.PIN, "rustc"], capture=True))
    cargo = Path(r.cmd(["rustup", "which", "--toolchain", r.PIN, "cargo"], capture=True))
    rust_version = r.cmd([rustc, "-vV"], capture=True)
    p.need(cargo.parent == rustc.parent and f"host: {RUST_HOST}" in rust_version.splitlines()
           and f"release: {r.PIN}" in rust_version.splitlines()
           and r.cmd([cargo, "-V"], capture=True).startswith(f"cargo {r.PIN} "),
           "wrong pinned Rust release or native host")
    epoch = p.git(args.repo, "show", "-s", "--format=%ct", args.commit).decode().strip()
    p.need(epoch.isascii() and epoch.isdecimal(), "invalid commit epoch")
    with tempfile.TemporaryDirectory(prefix="dur215-stable-spec-") as tmp:
        temp = Path(tmp).resolve()
        src = r.fresh_sources(temp, args.commit, export=lambda out, commit:
                              p.git(args.repo, "archive", "--format=zip", "--output", str(out), commit))
        env, target = r.build_env(temp, src, rustc.parent, epoch, "Linux-x64")
        for key in ("DUR_STORAGE_ROOT", "DUR_NET_ADDR", "GH_TOKEN", "GITHUB_TOKEN"):
            env.pop(key, None)
        env["LC_ALL"] = "C.UTF-8"
        r.fetch_compiler_deps(cargo, src, env)
        r.cmd([cargo, "build", "--release", "--bin", "dur-next", "--locked", "--offline"], src, env, capture=True)
        compiler = target / "release" / "dur-next"
        version = run([compiler, "--version"], temp, env)
        p.need(version.returncode == 0 and version.stdout == (CLI_VERSION + "\n").encode() and not version.stderr,
               "requires the exact stable compiler version; preview and development builds are refused")
        r.cmd([cargo, "fetch", "--manifest-path", "runtime/host/Cargo.toml", "--locked"], src,
              {**env, "CARGO_NET_OFFLINE": "false"}, capture=True)
        results = execute(compiler, info, temp, env, batch_host=True)
        report = {"schema": 1, "kind": "stable-spec-observation", "candidate": identity,
                  "attempt": args.attempt, "compiler_version": CLI_VERSION, "host": RUST_HOST,
                  "rust_release": r.PIN, "complete": True, "host_runtime": True,
                  "normative_sha256": identity["normative_sha256"], "fixtures_sha256": info["fixtures_sha256"],
                  "results": results, "actions_provenance_attested": False, "publish_allowed": False}
        r.write_json(args.output, report)
        return report


def coverage_fields(doc, identity, info):
    p.need(type(doc.get("schema")) is int and doc["schema"] == 1 and doc["candidate"] == identity
           and doc["compiler_version"] == CLI_VERSION and doc["host"] == RUST_HOST
           and doc["rust_release"] == r.PIN and doc["complete"] is True and doc["host_runtime"] is True
           and doc["normative_sha256"] == identity["normative_sha256"]
           and doc["fixtures_sha256"] == info["fixtures_sha256"] and doc["publish_allowed"] is False,
           "specification evidence is not the exact complete stable candidate")
    exact_results(doc["results"], info)


def validate_observation(doc, identity, info, attempt):
    p.fields(doc, ("schema", "kind", "candidate", "attempt", "compiler_version", "host", "rust_release",
                   "complete", "host_runtime", "normative_sha256", "fixtures_sha256", "results",
                   "actions_provenance_attested", "publish_allowed"), "stable spec observation")
    p.need(doc["kind"] == "stable-spec-observation" and positive(doc["attempt"])
           and doc["attempt"] == attempt and doc["actions_provenance_attested"] is False,
           "wrong stable specification attempt or observation kind")
    coverage_fields(doc, identity, info)


def validate_receipt(doc, identity, normative, *, repo):
    recorded, rule_doc, info = tracked(repo, identity["commit"], identity["tree"])
    p.need(identity == recorded and normative == rule_doc, "specification identity/input disagrees with tracked candidate")
    p.fields(doc, ("schema", "kind", "candidate", "compiler_version", "host", "rust_release",
                   "complete", "host_runtime", "normative_sha256", "fixtures_sha256", "results",
                   "actions", "job_id", "publish_allowed"), "stable specification receipt")
    p.need(doc["kind"] == "specification" and positive(doc["job_id"]), "invalid stable specification receipt")
    p.producer(doc["actions"], identity, WORKFLOW)
    coverage_fields(doc, identity, info)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=ROOT)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--tree", required=True)
    parser.add_argument("--attempt", required=True, type=int)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    try:
        identity, _, info = tracked(args.repo, args.commit, args.tree)
        report = observe(args, identity, info)
        print(json.dumps({"candidate": identity, "cases": len(report["results"]), "publish_allowed": False}))
        return 0
    except ERRORS as err:
        print(json.dumps({"publish_allowed": False, "error": str(err)}), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
