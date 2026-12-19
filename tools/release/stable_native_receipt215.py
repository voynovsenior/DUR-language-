#!/usr/bin/env python3
"""Read a completed stable-native Actions attempt; no release permissions are used."""
import argparse
from io import BytesIO
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
from zipfile import BadZipFile, ZipFile
from zlib import error as ZlibError

import native_matrix214 as matrix
import preflight214 as p
import repro214 as r
from release_output215 import exact_inventory, new_stage, retain
import stable_repro214 as stable
from stable_pipeline215 import target
from stable_repro_receipt214 import GitHub, raw_artifact, read_artifact, successful_artifacts, successful_attempt

MATRIX_FILE = "native-matrix-observations.json"
OBSERVATION_FILE = "host-observation.json"
IDENTIFY_JOB = "Validate exact candidate before consuming native runners"
COMPARE_JOB = "Compare native observations with exact tested ZIP bytes"
LABELS = {"Linux-x64": "ubuntu-24.04", "macOS-arm64": "macos-15",
          "macOS-x64": "macos-15-intel", "Windows-x64": "windows-2022"}


def unpack(raw, name):
    """Read the exact two regular inputs. No archive member is extracted to disk."""
    limits = {OBSERVATION_FILE: p.MAX_JSON, name: p.MAX_ZIP}
    with ZipFile(BytesIO(raw)) as archive:
        entries = archive.infolist()
        p.need(len(entries) == 2 and {entry.filename for entry in entries} == limits.keys(),
               "unexpected Actions native artifact inventory")
        for entry in entries:
            p.need(not entry.is_dir() and 0 < entry.file_size <= limits[entry.filename]
                   and (entry.external_attr >> 16) & 0o170000 in (0, stat.S_IFREG),
                   "unsafe or oversized Actions native artifact member")
        return archive.read(OBSERVATION_FILE), archive.read(name)


def finalize(api, identity, run_id, attempt, *, retain_archive=None):
    release = target(identity["version"])
    workflow = release.workflow("native")
    commit = identity["commit"]
    job_names = {variant: f"Native smoke / {variant}" for variant in p.HOSTS}
    expected = set(job_names.values()) | {IDENTIFY_JOB, COMPARE_JOB}
    repo_id, jobs = successful_attempt(api, identity, run_id, attempt, workflow, "stable-native", expected)
    names = {f"stable-native-{variant}-attempt-{attempt}": variant for variant in p.HOSTS}
    summary_name = f"native-matrix-observations-attempt-{attempt}"
    artifacts = successful_artifacts(api, run_id, names.keys() | {summary_name})
    hosts = {}
    local_hashes = {}
    for name, variant in sorted(names.items()):
        job = jobs[job_names[variant]]
        labels = job.get("labels")
        p.need(type(labels) is list and LABELS[variant] in labels and "self-hosted" not in labels,
               "native observation is not from the specified hosted runner")
        outer = raw_artifact(api, artifacts[name], name, repo_id, run_id, commit,
                             limit=p.MAX_ZIP + p.MAX_JSON + 1024 * 1024)
        observed, archive = unpack(outer, release.asset_name(variant))
        observation, asset = matrix.validate_host(observed, archive, identity, variant)
        hosts[variant] = {"variant": variant, "job_id": job["id"], "clean_runner": True,
                          "host": observation["host"], "compiler_version": observation["compiler_version"],
                          "checks": observation["checks"], "asset": asset}
        if retain_archive is not None:
            retain_archive(asset["name"], archive)
        local_hashes[variant] = {"zip_sha256": asset["sha256"], "observation_sha256": p.digest(observed)}
    remote = read_artifact(api, artifacts[summary_name], summary_name, MATRIX_FILE, repo_id, run_id, commit)
    local = {"schema": 1, "kind": "stable-native-matrix-observations", "candidate": identity,
             "hosts": local_hashes, "actions_provenance_attested": False, "publish_allowed": False}
    p.need(remote == local, "uploaded native matrix disagrees with host observations or tested ZIPs")
    return {"schema": 1, "kind": "native", "candidate": identity, "hosts": hosts,
            "actions": {"repository": p.REPO, "workflow": workflow, "head_sha": commit,
                        "run_id": run_id, "attempt": attempt, "artifact_id": artifacts[summary_name]["id"],
                        "conclusion": "success"},
            "publish_allowed": False}


def collect(api, identity, run_id, attempt, destination):
    release = target(identity["version"])
    with new_stage(destination) as (stage, final):
        def save(name, raw):
            with (stage / name).open("xb") as file:
                file.write(raw)

        receipt = finalize(api, identity, run_id, attempt, retain_archive=save)
        r.write_json(stage / "native.json", receipt)
        exact_inventory(stage, {"native.json", *(release.asset_name(variant) for variant in p.HOSTS)})
        retain(stage, final, "native.json")
    return receipt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    stable.common(parser, include_output=False)
    output = parser.add_mutually_exclusive_group(required=True)
    output.add_argument("--output", type=Path, help="write the native receipt without retaining ZIPs")
    output.add_argument("--collect-dir", type=Path, help="retain the exact verified ZIPs and native.json")
    parser.set_defaults(version="2.1.5")
    parser.add_argument("--run-id", type=int, required=True)
    args = parser.parse_args()
    try:
        destination = args.output if args.collect_dir is None else args.collect_dir
        p.need(not os.path.lexists(destination), "receipt output must be new")
        identity = matrix.frozen_identity(args.repo, args.commit, args.tree, version=args.version)
        p.blob(args.repo, args.commit, target(args.version).workflow("native"))
        if args.collect_dir is None:
            r.write_json(args.output, finalize(GitHub(), identity, args.run_id, args.attempt))
        else:
            collect(GitHub(), identity, args.run_id, args.attempt, args.collect_dir)
        print(json.dumps({"candidate": identity, "publish_allowed": False}, sort_keys=True))
        return 0
    except (ValueError, KeyError, TypeError, AttributeError, OSError, RuntimeError,
            BadZipFile, ZlibError, subprocess.SubprocessError) as err:
        print(json.dumps({"publish_allowed": False, "error": str(err)}, sort_keys=True), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
