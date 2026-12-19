#!/usr/bin/env python3
"""Build a pinned compiler pair and collect reviewable edit observations on one host."""

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

import edit_workload215 as edits
from bench import ROOT, SUFFIX, digest
from release_compare215 import approved_hex, runner_name

sys.path.insert(0, str(ROOT / "tools/release"))
import preflight214 as p
from release_output215 import new_stage, retain
import repro214 as repro
from stable_native214 import native_variant

MANIFEST = "observations.json"


def identify(repo, commit):
    p.need(approved_hex(commit, 40), "use a full exact Git commit ID")
    p.need(p.git(repo, "rev-parse", "--verify", commit + "^{commit}").decode().strip() == commit,
           "expected a selected commit rather than a tag")
    tree = p.git(repo, "rev-parse", "--verify", commit + "^{tree}").decode().strip()
    epoch = p.git(repo, "show", "-s", "--format=%ct", commit).decode().strip()
    p.need(approved_hex(tree, 40) and epoch.isascii() and epoch.isdecimal(),
           "invalid source tree ID or epoch")
    return {"commit": commit, "tree": tree, "epoch": epoch}


def selected_toolchain(variant):
    cargo = Path(repro.cmd(["rustup", "which", "--toolchain", repro.PIN, "cargo"], capture=True))
    rustc = Path(repro.cmd(["rustup", "which", "--toolchain", repro.PIN, "rustc"], capture=True))
    rust_id = repro.cmd([rustc, "-vV"], capture=True)
    p.need(cargo.parent == rustc.parent
           and f"release: {repro.PIN}" in rust_id.splitlines()
           and f"host: {repro.VARIANTS[variant]}" in rust_id.splitlines()
           and repro.cmd(["rustc", "-vV"], capture=True) == rust_id
           and repro.cmd([cargo, "-V"], capture=True).startswith(f"cargo {repro.PIN} "),
           "put the pinned native Rust toolchain on PATH for both builds and native oracles")
    return cargo


def build(repo, identity, lane, cargo, variant):
    lane.mkdir()
    src = repro.fresh_sources(lane, identity["commit"], export=lambda out, commit:
                              p.git(repo, "archive", "--format=zip", "--output", str(out), commit))
    env, build_dir = repro.build_env(lane, src, cargo.parent, identity["epoch"], variant)
    repro.fetch_compiler_deps(cargo, src, env)
    repro.cmd([cargo, "build", "--release", "--bin", "dur-next", "--locked", "--offline"],
              src, env, capture=True)
    binary = build_dir / "release" / ("dur-next" + SUFFIX)
    p.need(binary.is_file() and not binary.is_symlink() and binary.stat().st_size > 0,
           "exact source export did not build a regular compiler")
    return binary


def verify_pair(args):
    p.need(20 <= args.samples <= 101, "paired review needs 20..101 samples per scenario")
    edits.make_corpus(args.modules)
    p.need(args.runner_id is None or (
        runner_name(args.runner_id)
        and edits.runner_context(os.environ) in ("local", "github-self-hosted")),
        "only declare a dedicated runner on a local or self-hosted run")
    p.need(args.baseline != args.candidate, "baseline and candidate must differ")
    repo = args.repo.resolve(strict=True)
    variant = native_variant()
    p.need(variant in repro.VARIANTS, "unsupported native observation host")
    lanes = {role: identify(repo, commit) for role, commit in
             (("baseline", args.baseline), ("candidate", args.candidate))}
    order = ("baseline", "candidate") if args.order == "baseline-first" else ("candidate", "baseline")
    with new_stage(args.output) as (stage, destination):
        cargo = selected_toolchain(variant)
        with tempfile.TemporaryDirectory(prefix="dur215-pair-") as name:
            build_root = Path(name)
            binaries = {role: build(repo, lanes[role], build_root / role, cargo, variant)
                        for role in order}
            reports = {role: edits.run(binaries[role], args.samples, args.modules,
                                       lanes[role]["commit"], args.runner_id) for role in order}
            for key in ("machine", "corpus", "suite", "samples", "runner_id", "runner_context"):
                p.need(reports["baseline"][key] == reports["candidate"][key],
                       f"paired observations disagree about {key}")
            references = {}
            for role in order:
                report_path = stage / f"{role}.json"
                repro.write_json(report_path, reports[role])
                binary_path = stage / f"{role}-compiler.bin"
                with binary_path.open("xb") as target, binaries[role].open("rb") as source:
                    shutil.copyfileobj(source, target, 1024 * 1024)
                size = binary_path.stat().st_size
                compiler = reports[role]["compiler"]
                p.need(digest(binary_path) == compiler["sha256"] and size == compiler["size_bytes"],
                       "preserved compiler bytes differ from the measured compiler")
                references[role] = {"source": lanes[role], "report_sha256": digest(report_path),
                                    "binary_sha256": compiler["sha256"], "binary_size": size}
        summary = {"schema": "dur-perf-paired-edit-observations/1", "host": variant,
                   "measurement_order": order, "observations": references,
                   "stable_release_verified": False, "threshold_approval": False}
        repro.write_json(stage / MANIFEST, summary)
        retain(stage, destination, MANIFEST)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=ROOT)
    parser.add_argument("--baseline", required=True)
    parser.add_argument("--candidate", required=True)
    parser.add_argument("--samples", type=int, default=21)
    parser.add_argument("--modules", type=int, default=edits.DEFAULT_MODULES)
    parser.add_argument("--runner-id", help="operator-declared dedicated runner; not evidence of approval")
    parser.add_argument("--order", default="baseline-first", choices=("baseline-first", "candidate-first"))
    parser.add_argument("--output", type=Path, required=True, help="new directory, never overwritten")
    args = parser.parse_args()
    try:
        print(json.dumps(verify_pair(args), sort_keys=True))
    except (OSError, ValueError, TypeError, KeyError, RuntimeError, subprocess.SubprocessError) as err:
        parser.exit(1, f"paired edit observation failed: {err}\n")


if __name__ == "__main__":
    main()
