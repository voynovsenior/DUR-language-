#!/usr/bin/env python3
"""Read-only preflight for a reviewed, exact DUR 2.1.4 stable evidence bundle."""
import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import subprocess
import sys
import tempfile
from zipfile import BadZipFile, ZipFile
from zlib import error as ZlibError

import repro214
from stability import fields, need, object_pairs, read_manifest, reject_constant

VERSION = "2.1.4"
CLI_VERSION = "DUR Next " + VERSION
REPO = "voynovsenior/DUR-language-"
GATES = "docs/stability-gates-2.1.4.json"
NORMATIVE = "docs/specification/DUR-2.1.4-stable-rules.json"
HOSTS = frozenset(repro214.VARIANTS)
REPORTS = frozenset(("specification", "native", "reproducibility", "review"))
MAX_JSON = 4 * 1024 * 1024
MAX_ZIP = 128 * 1024 * 1024


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def sha(value, digits):
    return type(value) is str and bool(re.fullmatch(f"[0-9a-f]{{{digits}}}", value))


def parse(raw):
    return json.loads(raw.decode("utf-8"), object_pairs_hook=object_pairs,
                      parse_constant=reject_constant)


def relative(name):
    need(type(name) is str and 0 < len(name) <= 512 and "\\" not in name
         and ":" not in name and not any(ord(c) < 32 or ord(c) == 127 for c in name)
         and all(part not in ("", ".", "..") for part in name.split("/")), "unsafe evidence path")
    return PurePosixPath(name)


def read(path, limit):
    need(path.is_file() and not path.is_symlink(), f"not a regular input: {path.name}")
    with path.open("rb") as f:
        data = f.read(limit + 1)
    need(0 < len(data) <= limit, f"empty or oversized input: {path.name}")
    return data


def git(repo, *args):
    env = {k: v for k, v in os.environ.items()
           if k not in ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR", "GIT_INDEX_FILE",
                        "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES")}
    env.update(GIT_NO_LAZY_FETCH="1", GIT_TERMINAL_PROMPT="0")
    run = subprocess.run(["git", "--no-replace-objects", "-C", str(repo), *args],
                         capture_output=True, check=False, stdin=subprocess.DEVNULL,
                         timeout=30, env=env)
    need(run.returncode == 0, f"Git {args[0]} failed for the exact candidate")
    return run.stdout


def blob(repo, commit, file, limit=MAX_JSON):
    label = f"{commit}:{relative(file)}"
    size = int(git(repo, "cat-file", "-s", label))
    need(0 < size <= limit, f"empty or oversized tracked file: {file}")
    data = git(repo, "cat-file", "blob", label)
    need(len(data) == size, f"wrong tracked file length: {file}")
    return data


def tracked_gates(repo, commit, *, version=VERSION, gates_path=GATES):
    raw = blob(repo, commit, gates_path)
    inventory = parse(raw)
    need(type(inventory.get("gates")) is list and len(inventory["gates"]) <= 64,
         "invalid tracked gate inventory")
    # Read a pristine copy from Git objects, never a mutable working tree.
    with tempfile.TemporaryDirectory(prefix="dur214-gates-") as name:
        root = Path(name)
        manifest = root / "inventory.json"
        manifest.write_bytes(raw)
        copied = set()
        total = 0
        for g in inventory["gates"]:
            need(type(g.get("evidence")) is list and len(g["evidence"]) <= 32, "invalid tracked gate evidence")
            for ref in g["evidence"]:
                rel = relative(ref["path"])
                out = root / rel
                need(out != manifest, "evidence may not replace its manifest")
                if rel in copied:
                    continue
                copied.add(rel)
                data = blob(repo, commit, f"docs/{rel}")
                total += len(data)
                need(total <= 16 * 1024 * 1024, "tracked evidence exceeds total budget")
                out.parent.mkdir(parents=True, exist_ok=True)
                out.write_bytes(data)
        return read_manifest(manifest, version)


def load_ref(root, ref, limit):
    fields(ref, ("path", "sha256"), "evidence reference")
    relative(ref["path"])
    need(sha(ref["sha256"], 64), "invalid reference digest")
    p = root
    for part in ref["path"].split("/"):
        p = p / part
        need(not p.is_symlink(), "symlink in evidence path")
    need(root in p.resolve(strict=True).parents, "evidence escapes bundle")
    raw = read(p, limit)
    need(digest(raw) == ref["sha256"], f"changed evidence: {ref['path']}")
    return raw


def receipt(doc, identity, kind):
    need(doc.get("schema") == 1 and doc.get("kind") == kind and doc.get("candidate") == identity,
         f"{kind} report identity does not match the candidate")


def producer(doc, identity, suffix):
    fields(doc, ("repository", "workflow", "head_sha", "run_id", "attempt", "artifact_id", "conclusion"),
           "Actions receipt")
    need(doc["repository"] == REPO and doc["head_sha"] == identity["commit"] and doc["workflow"] == suffix
         and doc["conclusion"] == "success", "Actions receipt mismatch")
    for key in ("run_id", "attempt", "artifact_id"):
        need(type(doc[key]) is int and doc[key] > 0, f"invalid Actions {key}")


def check_specification(doc, identity, normative):
    receipt(doc, identity, "specification")
    fields(normative, ("schema", "version", "rules"), "normative inventory")
    need(normative["schema"] == 1 and normative["version"] == VERSION and type(normative["rules"]) is dict,
         "invalid tracked normative inventory")
    need(doc.get("compiler_version") == CLI_VERSION and doc.get("complete") is True
         and doc.get("host_runtime") is True, "requires exact stable compiler and complete host runtime specification")
    producer(doc["actions"], identity, ".github/workflows/2.1.4-stable-spec.yml")
    need(doc.get("normative_sha256") == identity["normative_sha256"], "normative inventory mismatch")
    rules = normative["rules"]
    operations = {"check-accept", "check-reject", "native-run", "host-runtime"}
    need(bool(rules) and all(type(k) is str and re.fullmatch(r"DUR-[A-Z0-9-]+", k)
         and type(v) is list and bool(v) and all(x in operations for x in v) and len(set(v)) == len(v)
         for k, v in rules.items()), "empty or invalid normative rule")
    expected = {(rule, operation) for rule, ops in rules.items() for operation in ops}
    need(operations == {op for _, op in expected}, "normative inventory omits positive/negative/native/host-runtime coverage")
    observed, ids = set(), set()
    for case in doc["results"]:
        fields(case, ("id", "rule", "operation", "passed"), "specification result")
        pair = (case["rule"], case["operation"])
        need(type(case["id"]) is str and bool(case["id"]) and case["id"] not in ids
             and pair in expected and case["passed"] is True, "unknown, duplicate or failed specification result")
        ids.add(case["id"])
        observed.add(pair)
    need(observed == expected, "not every normative rule/operation was tested")


def record_digest(data):
    return {"size": len(data), "sha256": digest(data)}


def verify_asset(raw, variant, *, version=VERSION):
    from io import BytesIO

    prefix = f"DUR-Next-{version}-{variant}"
    windows = variant.startswith("Windows")
    suffix = ".exe" if windows else ""
    cli, vm = "dur-next" + suffix, "dur" + suffix
    required_tools = {f"{prefix}/{cli}", f"{prefix}/{vm}"}
    members = {}
    seen = set()
    with ZipFile(BytesIO(raw)) as z:
        need(len(z.infolist()) <= 128 and sum(x.file_size for x in z.infolist()) <= MAX_ZIP,
             "oversized ZIP inventory")
        for entry in z.infolist():
            name = relative(entry.filename)
            key = entry.filename.casefold()
            need(not entry.is_dir() and len(name.parts) > 1 and name.parts[0] == prefix
                 and key not in seen and entry.file_size <= 32 * 1024 * 1024
                 and (entry.external_attr >> 16) & 0o170000 in (0, stat.S_IFREG),
                 "unsafe, ambiguous or non-stable ZIP entry")
            if entry.filename in required_tools and not windows:
                need(entry.create_system == 3 and (entry.external_attr >> 16) == (stat.S_IFREG | 0o755),
                     f"POSIX executable mode 0755 required: {entry.filename}")
            seen.add(key)
            members[entry.filename] = record_digest(z.read(entry))
    need(f"{prefix}/README-RU.md" in members and f"{prefix}/LICENSE.txt" in members,
         "ZIP is missing required usage and license files")
    for file in sorted(required_tools):
        need(file in members and members[file]["size"] > 0,
             f"missing or empty native binary: {file}")
    executable = members[f"{prefix}/{cli}"]
    return {**record_digest(raw), "name": f"{prefix}.zip", "members": members, "cli": executable}


def check_native(doc, identity, assets, *, version=VERSION):
    receipt(doc, identity, "native")
    producer(doc["actions"], identity, f".github/workflows/{version}-stable-native.yml")
    fields(doc["hosts"], HOSTS, "native host matrix")
    checks = {"compiler-tests", "host-library-tests", "fresh-install", "extract-zip",
              "toolchain-free-check", "native-example-run", "legacy-bytecode-roundtrip"}
    jobs = set()
    for variant, row in doc["hosts"].items():
        job = row["job_id"]
        need(type(job) is int and job > 0 and job not in jobs, "native proof needs distinct job IDs")
        jobs.add(job)
        need(row.get("variant") == variant and row.get("compiler_version") == f"DUR Next {version}"
             and row.get("clean_runner") is True and row.get("host") == repro214.VARIANTS[variant],
             "expected exact stable native compiler on a clean host")
        fields(row["checks"], checks, "native smoke tests")
        need(all(passed is True for passed in row["checks"].values()), "unsuccessful native host smoke")
        need(row["asset"] == assets[variant], "native test evidence used other artifact bytes")


def check_reproducibility(doc, identity, assets, *, version=VERSION, profile=repro214.PROFILE):
    receipt(doc, identity, "reproducibility")
    producer(doc["actions"], identity, f".github/workflows/{version}-stable-repro.yml")
    aggregate = doc["aggregate"]
    need(aggregate.get("commit") == identity["commit"] and aggregate.get("profile") == profile
         and aggregate.get("all_supported_hosts") is True and aggregate.get("reproducible") is True,
         "all-host stable reproducibility is not verified")
    hosts = aggregate["hosts"]
    need(type(hosts) is list and len(hosts) == len(HOSTS)
         and {row["variant"] for row in hosts} == HOSTS, "incomplete reproducibility matrix")
    jobs = set()
    for row in hosts:
        variant = row["variant"]
        a, b = row["lanes"]
        for lane, label in ((a, "a"), (b, "b")):
            job = lane["job_id"]
            need(type(job) is int and job > 0 and job not in jobs, "reproduction proof needs distinct job IDs")
            jobs.add(job)
            repro214.validate_record(lane, variant, label, identity["commit"], archive_version=version)
            need(lane["tree"] == identity["tree"], "reproduction used another source tree")
            need(lane["cli"] == assets[variant]["cli"]
                 and all(lane["archive"][k] == assets[variant][k]
                         for k in ("name", "members", "size", "sha256")),
                 "tested release ZIP did not match independently reproduced bytes")
        need(repro214.compare_pair(a, b)["reproducible"], "mismatched independent build lanes")


def check_review(doc, identity, gates, refs, assets):
    receipt(doc, identity, "review")
    need(doc.get("decision") == "passed" and doc.get("unresolved_blockers") == []
         and type(doc.get("reviewer")) is str and bool(doc["reviewer"].strip()),
         "no independent reviewer disposition")
    need(doc.get("reports") == {k: v["sha256"] for k, v in refs.items() if k != "review"},
         "review did not cover these exact reports")
    need(doc.get("assets") == {k: v["sha256"] for k, v in assets.items()}, "reviewed different asset bytes")
    need(doc.get("gates") == {g["id"]: sorted(x["sha256"] for x in g["evidence"]) for g in gates},
         "review did not cover exact evidence for every tracked gate")


def candidate_inputs(repo, commit, tree):
    need(sha(commit, 40) and sha(tree, 40), "use exact 40-character commit and tree IDs")
    need(git(repo, "rev-parse", "--verify", commit + "^{commit}").decode().strip() == commit,
         "candidate is not the exact commit")
    need(git(repo, "rev-parse", "--verify", commit + "^{tree}").decode().strip() == tree,
         "candidate source tree mismatch")
    gates = tracked_gates(repo, commit)
    blocked = [g["id"] for g in gates if g["status"] != "verified"]
    if blocked:
        return blocked, gates, None, None
    normative = blob(repo, commit, NORMATIVE)
    identity = {"repository": REPO, "version": VERSION, "commit": commit, "tree": tree,
                "normative_sha256": digest(normative)}
    return [], gates, identity, normative


def verify_contents(root, doc, identity, gates, normative):
    fields(doc, ("schema", "candidate", "reports", "assets"), "candidate bundle")
    need(doc["schema"] == 1 and doc["candidate"] == identity, "candidate bundle identity mismatch")
    fields(doc["reports"], REPORTS, "report references")
    fields(doc["assets"], HOSTS, "candidate assets")
    reports = {k: parse(load_ref(root, v, MAX_JSON)) for k, v in doc["reports"].items()}
    assets = {}
    for variant, ref in doc["assets"].items():
        need(ref["path"] == f"DUR-Next-{VERSION}-{variant}.zip", "expected exact stable release asset name")
        assets[variant] = verify_asset(load_ref(root, ref, MAX_ZIP), variant)
    check_specification(reports["specification"], identity, parse(normative))
    check_native(reports["native"], identity, assets)
    check_reproducibility(reports["reproducibility"], identity, assets)
    check_review(reports["review"], identity, gates, doc["reports"], assets)
    return assets


def verify(args):
    need(sha(args.expected_bundle_sha256, 64), "expected independent reviewed SHA-256")
    blocked, gates, identity, normative = candidate_inputs(args.repo, args.commit, args.tree)
    if blocked:
        return {"eligible_for_manual_review": False, "publish_allowed": False, "commit": args.commit, "tree": args.tree,
                "blocked": blocked}
    raw = read(args.bundle, MAX_JSON)
    need(digest(raw) == args.expected_bundle_sha256, "bundle does not match the independently reviewed digest")
    assets = verify_contents(args.bundle.parent.resolve(strict=True), parse(raw), identity, gates, normative)
    return {"eligible_for_manual_review": True, "commit": args.commit, "tree": args.tree,
            "assets": {k: a["sha256"] for k, a in assets.items()}, "publish_allowed": False}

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
        print(json.dumps(report, sort_keys=True))
        return 0 if report["eligible_for_manual_review"] else 1
    except (ValueError, KeyError, TypeError, AttributeError, OSError, RuntimeError, BadZipFile,
            ZlibError, subprocess.SubprocessError) as err:
        print(json.dumps({"eligible_for_manual_review": False, "publish_allowed": False, "error": str(err)}))
        return 2


if __name__ == "__main__":
    sys.exit(main())
