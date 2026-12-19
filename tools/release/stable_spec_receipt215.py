#!/usr/bin/env python3
"""Read canonical Actions run-attempt provenance for the stable specification receipt."""
import argparse
import json
import os
from pathlib import Path
import sys

import preflight214 as p
import repro214 as r
import stable_spec215 as spec
from stable_repro_receipt214 import GitHub, read_artifact


def finalize(api, identity, info, run_id, attempt):
    p.need(spec.positive(run_id) and spec.positive(attempt), "expected positive GitHub run/attempt IDs")
    commit = identity["commit"]
    base = f"runs/{run_id}/attempts/{attempt}"
    run = api.json(base)
    repo_id = run["repository"]["id"]
    p.need(run["id"] == run_id and run["run_attempt"] == attempt and run["head_sha"] == commit
           and run["head_commit"]["tree_id"] == identity["tree"] and spec.positive(repo_id)
           and run["repository"]["full_name"].lower() == p.REPO.lower()
           and run["head_repository"]["id"] == repo_id and run["status"] == "completed"
           and run["conclusion"] == "success" and run["event"] in ("push", "workflow_dispatch")
           and run["head_branch"] == f"release/{spec.VERSION}"
           and run["path"].partition("@")[0] == spec.WORKFLOW,
           "expected successful completed exact stable-spec Actions attempt on the candidate release branch")
    jobs = api.json(f"{base}/jobs?per_page=100")
    p.need(jobs["total_count"] == len(jobs["jobs"]) == 1, "expected exactly one stable-spec job")
    job = jobs["jobs"][0]
    p.need(job["name"] == spec.JOB and spec.positive(job["id"]) and job["run_id"] == run_id
           and job["head_sha"] == commit and job["status"] == "completed" and job["conclusion"] == "success",
           "stable-spec job was unsuccessful or used another candidate")
    artifacts = api.json(f"runs/{run_id}/artifacts?per_page=100")
    p.need(artifacts["total_count"] == len(artifacts["artifacts"]), "too many Actions artifacts to verify")
    name = spec.artifact_name(attempt)
    match = [row for row in artifacts["artifacts"] if row["name"] == name]
    p.need(len(match) == 1, "missing or ambiguous exact-attempt specification artifact")
    meta = match[0]
    report = read_artifact(api, meta, name, spec.OBSERVATION, repo_id, run_id, commit)
    spec.validate_observation(report, identity, info, attempt)
    result = {k: v for k, v in report.items() if k not in ("attempt", "actions_provenance_attested")}
    result.update(kind="specification", job_id=job["id"],
                  actions={"repository": p.REPO, "workflow": spec.WORKFLOW, "head_sha": commit,
                           "run_id": run_id, "attempt": attempt, "artifact_id": meta["id"],
                           "conclusion": "success"})
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=spec.ROOT)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--tree", required=True)
    parser.add_argument("--run-id", type=int, required=True)
    parser.add_argument("--attempt", type=int, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        p.need(not os.path.lexists(args.output), "receipt output must be new")
        identity, normative, info = spec.tracked(args.repo, args.commit, args.tree)
        p.blob(args.repo, args.commit, spec.WORKFLOW)
        receipt = finalize(GitHub(), identity, info, args.run_id, args.attempt)
        spec.validate_receipt(receipt, identity, normative, repo=args.repo)
        r.write_json(args.output, receipt)
        print(json.dumps({"candidate": identity, "publish_allowed": False}, sort_keys=True))
        return 0
    except spec.ERRORS as err:
        print(json.dumps({"publish_allowed": False, "error": str(err)}, sort_keys=True), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
