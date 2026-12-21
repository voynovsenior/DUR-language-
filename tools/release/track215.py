#!/usr/bin/env python3
"""Read the exact 2.1.5 release evidence status without creating any evidence or release."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace
from urllib.parse import urlencode
from zipfile import BadZipFile
from zlib import error as ZlibError

import preflight214 as p
import preflight215 as policy
import prepare215 as bundle
import stable_native_receipt215 as native
from stable_pipeline215 import target
import stable_repro214 as repro
from stable_repro_receipt214 import GitHub, successful_artifacts, successful_attempt
import stable_spec215 as spec

BRANCH = f"release/{policy.VERSION}"
RELEASE = target(policy.VERSION)
ERRORS = (ValueError, KeyError, TypeError, AttributeError, OSError, RuntimeError,
          ImportError, BadZipFile, ZlibError, subprocess.SubprocessError)


def workflow_path(kind):
    return spec.WORKFLOW if kind == "specification" else RELEASE.workflow(
        "native" if kind == "native" else "repro")


def job_names(kind):
    if kind == "specification":
        return {spec.JOB}
    if kind == "native":
        return {native.IDENTIFY_JOB, native.COMPARE_JOB, *(f"Native smoke / {variant}" for variant in p.HOSTS)}
    return {repro.IDENTIFY_JOB, repro.COMPARE_JOB, *(repro.job_name(*pair) for pair in repro.PAIRS)}


def artifact_names(kind, attempt):
    if kind == "specification":
        return {spec.artifact_name(attempt)}
    if kind == "native":
        return {f"native-matrix-observations-attempt-{attempt}",
                *(f"stable-native-{variant}-attempt-{attempt}" for variant in p.HOSTS)}
    return {repro.aggregate_name(attempt), *(repro.lane_name(*pair, attempt) for pair in repro.PAIRS)}


def run_route(commit):
    query = urlencode({"head_sha": commit, "branch": BRANCH, "per_page": 50})
    return f"runs?{query}"


def list_runs(api, commit):
    route = run_route(commit)
    index = api.json(route)
    total = index["total_count"]
    # Filtered Actions searches expose at most 1,000 results.
    # https://docs.github.com/en/rest/actions/workflow-runs#list-workflow-runs-for-a-repository
    p.need(type(total) is int and 0 <= total < 1000, "incomplete GitHub workflow run list")
    first_page = index
    runs, seen = [], set()
    for page in range(1, max(1, (total + 49) // 50) + 1):
        if page != 1:
            index = api.json(f"{route}&page={page}")
        rows = index["workflow_runs"]
        p.need(type(index["total_count"]) is int and index["total_count"] == total
               and type(rows) is list and len(rows) == min(50, total - len(runs)),
               "incomplete GitHub workflow run list")
        for row in rows:
            ident = row["id"]
            p.need(repro.positive(ident) and ident not in seen, "ambiguous GitHub workflow run list")
            seen.add(ident)
        runs.extend(rows)
    if total > 50:
        # Recheck the leading page for ordinary concurrent insertions, reruns
        # and deletions. The API does not provide an atomic list snapshot.
        p.need(api.json(route) == first_page, "GitHub workflow run list changed during pagination")
    return runs


def exact_run(run, identity, path):
    return (repro.positive(run["id"]) and repro.positive(run["run_number"]) and repro.positive(run["run_attempt"])
            and run["head_sha"] == identity["commit"] and run["head_commit"]["tree_id"] == identity["tree"]
            and run["path"].partition("@")[0] == path and run["head_branch"] == BRANCH
            and run["event"] in ("push", "workflow_dispatch")
            and run["repository"]["full_name"].lower() == p.REPO.lower()
            and repro.positive(run["repository"]["id"])
            and run["head_repository"]["id"] == run["repository"]["id"])


def artifact_index(api, run, repo_id, names):
    exact = successful_artifacts(api, run["id"], names)
    index = {}
    for name in sorted(exact):
        row = exact[name]
        related = row["workflow_run"]
        digest = row["digest"]
        p.need(repro.positive(row["id"]) and repro.positive(row["size_in_bytes"]) and row["expired"] is False
               and type(digest) is str and digest.startswith("sha256:") and p.sha(digest[7:], 64)
               and related["id"] == run["id"] and related["head_sha"] == run["head_sha"]
               and related["repository_id"] == related["head_repository_id"] == repo_id,
               "expired artifact or missing exact-run digest, metadata or size")
        index[name] = {"artifact_id": row["id"], "size": row["size_in_bytes"], "sha256": digest[7:]}
    return index


def workflow_status(api, identity, kind, *, runs=None):
    path = workflow_path(kind)
    base = {"workflow": path, "branch": BRANCH, "receipt_verified": False}
    try:
        if runs is None:
            runs = list_runs(api, identity["commit"])
        matches = [run for run in runs if exact_run(run, identity, path)]
        if not matches:
            return {**base, "status": "no_exact_run"}
        p.need(len({r["id"] for r in matches}) == len(matches)
               and len({r["run_number"] for r in matches}) == len(matches),
               "ambiguous exact GitHub run list")
        run = max(matches, key=lambda match: match["run_number"])
        status, conclusion = run["status"], run["conclusion"]
        p.need(status in ("queued", "in_progress", "completed", "waiting", "pending", "requested")
               and (status != "completed" or (type(conclusion) is str and bool(conclusion))),
               "invalid GitHub run status")
    except ERRORS as err:
        return {**base, "status": "lookup_unavailable", "reason": str(err)}
    run_id, attempt = run["id"], run["run_attempt"]
    base.update(run_id=run_id, attempt=attempt, url=f"https://github.com/{p.REPO}/actions/runs/{run_id}/attempts/{attempt}")
    if status != "completed":
        return {**base, "status": "not_completed", "run_status": status}
    if conclusion != "success":
        return {**base, "status": "completed_without_success", "conclusion": conclusion}
    try:
        # Re-read the specific attempt; a run-list row alone is not proof of a job or artifact.
        repo_id, jobs = successful_attempt(api, identity, run_id, attempt, path,
                                           f"stable-{kind}", job_names(kind))
        artifacts = artifact_index(api, run, repo_id, artifact_names(kind, attempt))
        return {**base, "status": "artifacts_listed", "job_ids": {n: jobs[n]["id"] for n in sorted(jobs)},
                "artifacts": artifacts, "artifact_bytes_verified": False}
    except ERRORS as err:
        return {**base, "status": "successful_run_evidence_unavailable", "reason": str(err)}


def local_gates(repo, commit, tree):
    p.need(p.sha(commit, 40) and p.sha(tree, 40), "use exact 40-character commit and tree IDs")
    p.need(p.git(repo, "rev-parse", "--verify", commit + "^{commit}").decode().strip() == commit
           and p.git(repo, "rev-parse", "--verify", commit + "^{tree}").decode().strip() == tree,
           "candidate commit/tree mismatch")
    gates = p.tracked_gates(repo, commit, version=policy.VERSION, gates_path=policy.GATES)
    blocked = [gate["id"] for gate in gates if gate["status"] != "verified"]
    return {"verified": len(gates) - len(blocked), "required": len(gates), "blocked": blocked}


def snapshot(args, api=None):
    gates = local_gates(args.repo, args.commit, args.tree)
    identity = {"repository": p.REPO, "version": policy.VERSION, "commit": args.commit, "tree": args.tree}
    try:
        _, _, info = spec.tracked(args.repo, args.commit, args.tree)
        spec_input = {"status": "tracked_input_valid", "cases": len(info["cases"]), "conformance_verified": False}
    except ERRORS as err:
        spec_input = {"status": "missing_or_invalid_tracked_input", "reason": str(err), "conformance_verified": False}
    workflows = {}
    listed, lookup_error = None, None
    for kind in ("specification", "native", "reproducibility"):
        path = workflow_path(kind)
        initial = {"workflow": path, "branch": BRANCH, "receipt_verified": False}
        try:
            p.blob(args.repo, args.commit, path)
        except ERRORS as err:
            workflows[kind] = {**initial, "status": "missing_or_invalid_tracked_workflow", "reason": str(err)}
            continue
        if api is None:
            workflows[kind] = {**initial, "status": "not_checked"}
            continue
        if listed is None and lookup_error is None:
            try:
                listed = list_runs(api, identity["commit"])
            except ERRORS as err:
                lookup_error = str(err)
        workflows[kind] = ({**initial, "status": "lookup_unavailable", "reason": lookup_error}
                           if lookup_error is not None else workflow_status(api, identity, kind, runs=listed))

    local_bundle = {"status": "not_checked", "eligible_for_manual_review": False}
    if args.bundle_dir is not None:
        try:
            _, outcome = bundle.verify(SimpleNamespace(repo=args.repo, commit=args.commit, tree=args.tree,
                                      input_dir=args.bundle_dir, expected_bundle_sha256=args.expected_bundle_sha256))
            local_bundle = {"status": "checked", **outcome}
        except ERRORS as err:
            local_bundle = {"status": "rejected", "eligible_for_manual_review": False, "reason": str(err)}
    return {"schema": 1, "candidate": identity, "gates": gates, "normative_input": spec_input,
            "workflows": workflows, "local_bundle": local_bundle, "publish_allowed": False,
            "scope": "Read-only status. Listed Actions artifacts are not validated receipts, and no reviewer approval is created."}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--commit", required=True)
    parser.add_argument("--tree", required=True)
    parser.add_argument("--local-only", action="store_true", help="skip GitHub Actions lookups")
    parser.add_argument("--bundle-dir", type=Path, help="optionally run full local preflight with a protected digest")
    parser.add_argument("--expected-bundle-sha256", help="independently obtained protected review digest")
    args = parser.parse_args()
    if (args.bundle_dir is None) != (args.expected_bundle_sha256 is None):
        parser.error("--bundle-dir and --expected-bundle-sha256 must be supplied together")
    try:
        doc = snapshot(args, None if args.local_only else GitHub())
        code = 0
    except ERRORS as err:
        doc = {"publish_allowed": False, "error": str(err)}
        code = 2
    print(json.dumps(doc, sort_keys=True))
    return code


if __name__ == "__main__":
    sys.exit(main())
