#!/usr/bin/env python3
"""Read a completed stable-repro Actions attempt and create a preflight-format receipt."""
import argparse
from io import BytesIO
import json
import os
import stat
import subprocess
import sys
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from zipfile import BadZipFile, ZipFile
from zlib import error as ZlibError

import native_matrix214 as matrix
import preflight214 as p
import repro214 as r
import stable_repro214 as stable
from stable_pipeline215 import target


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class GitHub:
    """Fixed HTTPS API; never sends the GitHub token to signed artifact storage."""
    def __init__(self):
        self.opener = build_opener(NoRedirect())
        self.headers = {"Accept": "application/vnd.github+json",
                        "X-GitHub-Api-Version": "2022-11-28",
                        "User-Agent": "dur214-stable-repro-receipt"}
        token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
        if token:
            self.headers["Authorization"] = f"Bearer {token}"

    @staticmethod
    def bounded(response, limit=p.MAX_JSON):
        raw = response.read(limit + 1)
        p.need(0 < len(raw) <= limit, "Actions response exceeds receipt input budget")
        return raw

    def request(self, route):
        url = f"https://api.github.com/repos/{p.REPO}/actions/{route}"
        return self.opener.open(Request(url, headers=self.headers), timeout=30)

    def json(self, route):
        try:
            with self.request(route) as response:
                return p.parse(self.bounded(response))
        except HTTPError as err:
            raise ValueError(f"GitHub Actions metadata HTTP {err.code}") from None
        except URLError:
            raise ValueError("could not read GitHub Actions metadata") from None

    def archive(self, artifact_id, *, limit=p.MAX_JSON):
        try:
            with self.request(f"artifacts/{artifact_id}/zip") as response:
                return self.bounded(response, limit)
        except HTTPError as err:
            p.need(err.code == 302, f"GitHub Actions artifact download HTTP {err.code}")
            url = err.headers["Location"]
            signed = urlsplit(url or "")
            p.need(signed.scheme == "https" and signed.port in (None, 443) and signed.username is None
                   and signed.password is None and (signed.hostname or "").endswith(
                       (".blob.core.windows.net", ".actions.githubusercontent.com")),
                   "unexpected GitHub artifact storage destination")
        except URLError:
            raise ValueError("could not contact GitHub Actions artifact API") from None
        try:
            with self.opener.open(Request(url, headers={"User-Agent": self.headers["User-Agent"]}), timeout=30) as response:
                return self.bounded(response, limit)
        except (HTTPError, URLError):
            raise ValueError("could not read artifact from signed HTTPS storage") from None


def raw_artifact(api, meta, name, repo_id, run_id, commit, *, limit=p.MAX_JSON):
    wanted = meta["workflow_run"]
    p.need(stable.positive(meta["id"]) and meta["name"] == name
           and wanted["id"] == run_id and wanted["head_sha"] == commit
           and wanted["repository_id"] == wanted["head_repository_id"] == repo_id and meta["expired"] is False,
           "expired or mismatched Actions artifact metadata")
    raw = api.archive(meta["id"]) if limit == p.MAX_JSON else api.archive(meta["id"], limit=limit)
    p.need(0 < len(raw) <= limit, "Actions artifact exceeds receipt input budget")
    p.need(meta["digest"] == "sha256:" + p.digest(raw) and meta["size_in_bytes"] == len(raw),
           "Actions artifact bytes differ from GitHub digest or size")
    return raw


def read_artifact(api, meta, name, filename, repo_id, run_id, commit):
    raw = raw_artifact(api, meta, name, repo_id, run_id, commit)
    with ZipFile(BytesIO(raw)) as zipped:
        entries = zipped.infolist()
        p.need(len(entries) == 1 and entries[0].filename == filename
               and not entries[0].is_dir() and entries[0].file_size <= p.MAX_JSON
               and (entries[0].external_attr >> 16) & 0o170000 in (0, stat.S_IFREG),
               "unexpected Actions observation archive contents")
        return p.parse(zipped.read(entries[0]))


def successful_attempt(api, identity, run_id, attempt, workflow, label, expected):
    p.need(stable.positive(run_id) and stable.positive(attempt), "expected positive GitHub run and attempt IDs")
    commit = identity["commit"]
    base = f"runs/{run_id}/attempts/{attempt}"
    run = api.json(base)
    repo_id = run["repository"]["id"]
    p.need(run["id"] == run_id and run["run_attempt"] == attempt and run["head_sha"] == commit
           and run["head_commit"]["tree_id"] == identity["tree"] and stable.positive(repo_id)
           and run["repository"]["full_name"].lower() == p.REPO.lower()
           and run["head_repository"]["id"] == repo_id and run["status"] == "completed"
           and run["conclusion"] == "success" and run["event"] in ("push", "workflow_dispatch")
           and run["path"].partition("@")[0] == workflow,
           f"expected successful completed exact {label} Actions attempt in the release repository")
    jobs = api.json(f"{base}/jobs?per_page=100")
    p.need(jobs["total_count"] == len(jobs["jobs"]) == len(expected), "missing or unexpected attempt jobs")
    by_name = {}
    seen = set()
    for job in jobs["jobs"]:
        p.need(job["name"] in expected and job["name"] not in by_name
               and stable.positive(job["id"]) and job["id"] not in seen and job["run_id"] == run_id
               and job["head_sha"] == commit and job["status"] == "completed" and job["conclusion"] == "success",
               "unsuccessful or unrelated attempt job")
        by_name[job["name"]] = job
        seen.add(job["id"])
    return repo_id, by_name


def successful_artifacts(api, run_id, names):
    artifacts = api.json(f"runs/{run_id}/artifacts?per_page=100")
    p.need(artifacts["total_count"] == len(artifacts["artifacts"]), "too many Actions artifacts to verify")
    by_artifact = {}
    used_ids = set()
    for row in artifacts["artifacts"]:
        if row["name"] in names:
            p.need(row["name"] not in by_artifact and row["id"] not in used_ids, "duplicate Actions artifact")
            by_artifact[row["name"]] = row
            used_ids.add(row["id"])
    p.need(by_artifact.keys() == names, "missing attempt-specific Actions observations")

    return by_artifact


def finalize(api, identity, epoch, run_id, attempt):
    commit = identity["commit"]
    workflow = target(identity["version"]).workflow("repro")
    expected = {stable.job_name(*pair) for pair in stable.PAIRS} | {stable.IDENTIFY_JOB, stable.COMPARE_JOB}
    repo_id, jobs = successful_attempt(api, identity, run_id, attempt, workflow, "stable-repro", expected)
    names = {stable.lane_name(*pair, attempt): pair for pair in stable.PAIRS}
    final_name = stable.aggregate_name(attempt)
    by_artifact = successful_artifacts(api, run_id, names.keys() | {final_name})

    def get(name, filename):
        return read_artifact(api, by_artifact[name], name, filename, repo_id, run_id, commit)

    records = {pair: get(name, stable.LANE_FILE) for name, pair in names.items()}
    combined = stable.aggregate(records, identity, epoch, attempt)
    p.need(combined == get(final_name, stable.MATRIX_FILE), "uploaded matrix disagrees with independent lane observations")
    for row in combined["hosts"]:
        for lane in row["lanes"]:
            lane["job_id"] = jobs[stable.job_name(row["variant"], lane["lane"])]["id"]
    # This mirrors the preflight schema; actual release asset bytes and protected
    # maintainer review are required separately and never provided by this command.
    return {"schema": 1, "kind": "reproducibility", "candidate": identity,
            "actions": {"repository": p.REPO, "workflow": workflow, "head_sha": commit,
                        "run_id": run_id, "attempt": attempt, "artifact_id": by_artifact[final_name]["id"],
                        "conclusion": "success"},
            "aggregate": combined, "publish_allowed": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    stable.common(parser)
    parser.add_argument("--run-id", type=int, required=True)
    args = parser.parse_args()
    try:
        p.need(not os.path.lexists(args.output), "receipt output must be new")
        identity = matrix.frozen_identity(args.repo, args.commit, args.tree, version=args.version)
        p.blob(args.repo, args.commit, target(args.version).workflow("repro"))
        epoch = stable.source_epoch(args.repo, args.commit)
        receipt = finalize(GitHub(), identity, epoch, args.run_id, args.attempt)
        r.write_json(args.output, receipt)
        print(json.dumps({"candidate": identity, "publish_allowed": False}, sort_keys=True))
        return 0
    except (ValueError, KeyError, TypeError, AttributeError, OSError, RuntimeError,
            BadZipFile, ZlibError, subprocess.SubprocessError) as err:
        print(json.dumps({"publish_allowed": False, "error": str(err)}, sort_keys=True), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
