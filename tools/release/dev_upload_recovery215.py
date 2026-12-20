#!/usr/bin/env python3
"""Read-only operator check for a failed development ZIP upload. Never reruns jobs."""
import argparse
import json
import re
import subprocess
import sys

REPO = "voynovsenior/DUR-language-"
BRANCH = "dev/dur-2.1.5-readiness"
WORKFLOW = ".github/workflows/2.1.5-dev.yml"
UPLOAD = "Make the verified development ZIP available in Actions (not a release)"
PREP = ("Verify native programs from extracted development ZIP",
        "Verify development artifact identity checks", "Record development ZIP checksum and exact run")
VARIANTS = ("macOS-arm64", "macOS-x64", "Windows-x64", "Linux-x64")


def need(ok, explanation):
    if not ok:
        raise ValueError(explanation)


def artifact_name(variant, attempt):
    return f"DUR-Next-2.1.5-dev-{variant}-attempt-{attempt}"


def decide(commit, variant, run_id, attempt, job_id, run, job, logs, listing):
    need(variant in VARIANTS and re.fullmatch(r"[a-f0-9]{40}", commit) and
         all(type(x) is int and x > 0 for x in (run_id, attempt, job_id)), "invalid identifiers")
    need(run["id"] == run_id and run["run_attempt"] == attempt and run["head_sha"] == commit and
         run["path"] == WORKFLOW and run["event"] == "push" and run["head_branch"] == BRANCH and
         run["repository"]["full_name"] == REPO == run["head_repository"]["full_name"],
         "not the exact development workflow, commit and current attempt")
    need(run["status"] == "completed" and run["conclusion"] == "failure",
         "wait for the entire failed workflow attempt to finish")
    need(job["id"] == job_id and job["run_id"] == run_id and job["run_attempt"] == attempt and
         job["head_sha"] == commit and job["name"] == f"2.1.5-dev ({variant})" and
         job["status"] == "completed" and job["conclusion"] == "failure", "wrong job, attempt or result")
    steps = job["steps"]
    names = [s["name"] for s in steps]
    wanted = (*PREP, UPLOAD)
    need(all(names.count(n) == 1 for n in wanted) and
         [n for n in names if n in wanted] == list(wanted), "missing or ambiguous preparation steps")
    need(all(steps[names.index(n)]["conclusion"] == "success" for n in PREP) and
         [s["name"] for s in steps if s["conclusion"] not in ("success", "skipped")] == [UPLOAD] and
         steps[names.index(UPLOAD)]["conclusion"] == "failure", "not an isolated upload failure")
    # gh run view --log-failed prefixes every line with JOB<TAB>STEP<TAB>.
    need(any(len(parts) == 3 and parts[0] == job["name"] and parts[1] == UPLOAD and
             "##[error]" in parts[2] and "getaddrinfo ENOTFOUND " in parts[2]
             for parts in (line.split("\t", 2) for line in logs.splitlines())), "no upload-step DNS error")
    # Accept only an explicitly empty filtered result. An expired, partial,
    # unrelated or malformed row cannot be treated as proof of absence.
    need(type(listing) is dict and type(listing.get("total_count")) is int and
         listing["total_count"] == 0 and type(listing.get("artifacts")) is list and
         not listing["artifacts"], "attempt artifact is present or its listing is ambiguous")
    return f"gh run rerun --repo {REPO} --job {job_id}"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--variant", choices=VARIANTS, required=True)
    for key in ("run", "attempt", "job"):
        parser.add_argument("--" + key, type=int, required=True)
    ns = parser.parse_args()
    try:
        # Logs can contain signed, time-limited URLs; never print them.
        def read(*args):
            return subprocess.check_output(["gh", *args], text=True, timeout=90, stderr=subprocess.DEVNULL)
        run = json.loads(read("api", f"repos/{REPO}/actions/runs/{ns.run}"))
        job = json.loads(read("api", f"repos/{REPO}/actions/jobs/{ns.job}"))
        logs = read("run", "view", "--repo", REPO, "--job", str(ns.job), "--log-failed")
        # Name-filtered GET with one row: no pagination is needed because any
        # row or any reported nonzero total unconditionally blocks the plan.
        listing = json.loads(read(
            "api", "--method", "GET", f"repos/{REPO}/actions/runs/{ns.run}/artifacts",
            "-f", f"name={artifact_name(ns.variant, ns.attempt)}", "-F", "per_page=1",
        ))
        cmd = decide(ns.commit, ns.variant, ns.run, ns.attempt, ns.job, run, job, logs, listing)
    except (OSError, KeyError, TypeError, ValueError, subprocess.SubprocessError) as err:
        print(f"no retry recommended: {err}", file=sys.stderr)
        return 2
    print("Not executed. Retry only the failed job in a new attempt:\n" + cmd)
    print("Confirm the new job succeeds, then verify its new attempt-specific artifact before sharing.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
