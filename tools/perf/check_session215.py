#!/usr/bin/env python3
"""Measure scoped source edits with and without the in-memory DUR syntax cache."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import queue
import re
import subprocess
import tempfile
import threading
import time

from bench import digest, measurement
from edit_workload215 import ENTRY, PROVIDER, changed, contents, make_corpus, no_toolchain, unique, write_revision


def fresh(compiler, cwd, env, frame=None):
    command = "check-json" if frame is None else "check-project-overlay-json"
    source = {"stdin": subprocess.DEVNULL} if frame is None else {"input": frame}
    start = time.perf_counter_ns()
    run = subprocess.run([compiler, command, ENTRY], cwd=cwd, env=env,
                         capture_output=True, timeout=30, **source)
    elapsed = (time.perf_counter_ns() - start) / 1e6
    reply = json.loads(run.stdout, object_pairs_hook=unique)
    if run.stderr or run.returncode != (0 if reply["ok"] else 1):
        raise ValueError(f"fresh check failed unexpectedly: {run.stderr[:500]!r}")
    return elapsed, reply


class Client:
    def __init__(self, compiler, cwd, env, *, timeout=30):
        self.process = subprocess.Popen([compiler, "check-session", ENTRY], cwd=cwd, env=env,
                                        stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                        stderr=subprocess.PIPE)
        self.timeout = timeout
        self.timed_out = False
        self.replies = queue.Queue(2)
        self.reader = threading.Thread(target=self._read, daemon=True)
        self.reader.start()

    def _read(self):
        for line in self.process.stdout:
            self.replies.put((time.perf_counter_ns(), line), timeout=self.timeout)

    def check(self, frame=None):
        request = b"check\n" if frame is None else b"overlay %d\n" % len(frame) + frame

        start = 0

        def write():
            nonlocal start
            start = time.perf_counter_ns()
            try:
                self.process.stdin.write(request)
                self.process.stdin.flush()
            except OSError as err:
                self.replies.put((None, err), timeout=self.timeout)

        # A framed request can exceed the pipe capacity. An unresponsive
        # compiler must time out on writes as well as on reads.
        writer = threading.Thread(target=write, daemon=True)
        writer.start()
        try:
            stop, line = self.replies.get(timeout=self.timeout)
        except queue.Empty as err:
            self.timed_out = True
            self.process.kill()
            raise TimeoutError("check-session did not answer") from err
        finally:
            writer.join(timeout=self.timeout)
        if isinstance(line, OSError):
            raise line
        result = json.loads(line, object_pairs_hook=unique)
        if set(result) != {"schema", "cache", "report"} or result["schema"] != 1:
            raise ValueError(f"invalid check-session reply: {result!r}")
        return (stop - start) / 1e6, result["report"], result["cache"]

    def close(self):
        try:
            self.process.stdin.close()
        except BrokenPipeError:
            pass
        try:
            status = self.process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait()
            raise
        self.reader.join(timeout=5)
        stderr = self.process.stderr.read()
        self.process.stdout.close()
        self.process.stderr.close()
        if not self.timed_out and (status or stderr):
            raise ValueError(f"check-session ended with {status}: {stderr[:500]!r}")


STAGES = ("unchanged", "local_body_edit", "stale_signature", "fix_consumer")
LARGE_WORKERS = 49
LARGE_STATEMENTS_PER_FILE = 2_000


def make_large_corpus():
    """100,000 real assignment lines within the existing project limits."""
    files = {}
    main = ["module app scoped;", "import settings;"]
    calls = ["int main(){", "mut int total=0;"]
    for index in range(LARGE_WORKERS):
        name = f"worker_{index:02}"
        main.append(f"import {name};")
        calls.append(f"total+={name}.score();")
        statement = (f"a+={index % 9 + 1};\n").encode("ascii")
        files[f"{name}.dur"] = (f"module {name};\npub int score(){{\nmut int a=0;\n".encode("ascii")
                                + statement * LARGE_STATEMENTS_PER_FILE
                                + b"return a;\n}\n")
    entry = ("\n".join(main + calls) + "\nreturn settings.bias(total);\n}\n").encode("ascii")
    header = b"module settings;\npub int bias(int n){\nmut int a=n;\n"
    body_code = b"a+=1;\n" * LARGE_STATEMENTS_PER_FILE
    tail = b"return a;\n}\n"
    files[ENTRY] = entry
    files[PROVIDER] = header + body_code + tail
    edited = body_code.replace(b"a+=1;", b"a+=2;", 1)
    body = {**files, PROVIDER: header + edited + tail}
    signature_header = header.replace(b"bias(int n)", b"bias(int n,int delta)")
    signature = {**body,
                 PROVIDER: signature_header + edited + b"return a+delta;\n}\n",
                 ENTRY: entry.replace(b"settings.bias(total)", b"settings.bias(total,3)")}
    return files, body, signature


def project_frame(base, revision):
    return b"DUR-OVERLAY-1\n" + b"".join(
        name.encode() + b"\t" + str(len(revision[name])).encode("ascii") + b"\n" + revision[name]
        for name in changed(base, revision)
    )


def report_key(report):
    # JSON booleans and integers are distinct even though True == 1 in Python.
    return json.dumps(report, sort_keys=True, separators=(",", ":"), allow_nan=False)


def check_saved_oracles(compiler, directory, env, stages, observed):
    """Compare every measured overlay reply with a fresh, saved-file check."""
    # Materialize in separate directories *after* timing so writing the oracle
    # corpus neither changes saved editor inputs nor warms the measured runs.
    with tempfile.TemporaryDirectory(prefix="saved-oracle-", dir=directory) as tmp:
        for label, revision in stages.items():
            wd = Path(tmp) / label
            wd.mkdir()
            write_revision(wd, revision, {})
            _, reference = fresh(compiler, wd, env)
            if observed[label] != {report_key(reference)}:
                raise ValueError(f"{label}: overlay diagnostics differ from saved-file check")


def check_discarded_overlay(client, base, stale, observed):
    # Untimed: switch this same session from a failing unsaved edit to the
    # ordinary saved-file request. Both full reports must match the measured
    # reports, independently compared with saved-file checks below.
    for label, frame in (("stale_signature", project_frame(base, stale)), ("unchanged", None)):
        _, reply, _ = client.check(frame)
        if observed[label] != {report_key(reply)}:
            raise ValueError(f"{label}: discarding overlay did not reproduce expected diagnostics")


VERSIONS = ("2.1.5-dev", "2.1.5")


def check_version(result, expected):
    if expected not in VERSIONS:
        raise ValueError("unsupported expected 2.1.5 compiler version")
    label = "DUR Next " + expected
    raw = label.encode("ascii")
    if result.returncode or result.stderr or result.stdout not in (raw + b"\n", raw + b"\r\n"):
        raise ValueError("unexpected compiler version (expected " + label + ")")
    return label


def revision_sha256(revision):
    # File names as well as file bytes identify the scoped module graph.
    inventory = json.dumps(contents(revision), sort_keys=True, separators=(",", ":")).encode("ascii")
    return hashlib.sha256(inventory).hexdigest()


def run(compiler, modules, samples, directory, *, large=False, commit=None, project_frames=False,
        expected_version="2.1.5-dev"):
    if commit is not None and not re.fullmatch(r"[a-f0-9]{40}", commit):
        raise ValueError("--compiler-commit requires a full lowercase commit SHA")
    if expected_version == "2.1.5" and (commit is None or commit == "0" * 40):
        raise ValueError("stable-version measurement requires an exact operator-reported commit")
    identity = {"sha256": digest(compiler), "operator_reported_commit": commit}
    base, body, signature = make_large_corpus() if large else make_corpus(modules)[0]
    stale = {**body, PROVIDER: signature[PROVIDER]}
    stages = dict(zip(STAGES, (base, body, stale, signature)))
    env = no_toolchain(directory / "no-external-tools", os.environ)
    version = subprocess.run([compiler, "--version"], env=env, capture_output=True, timeout=15)
    version_label = check_version(version, expected_version)
    write_revision(directory, base, {})
    client = Client(compiler, directory, env)
    timings = {name: {"fresh": [], "session": []} for name in STAGES}
    caches = {}
    overlay_reports = {label: set() for label in stages}
    files = len(base)
    def activate(revision, previous):
        if project_frames:
            return project_frame(base, revision)
        write_revision(directory, revision, previous)
        return None

    try:
        initial = client.check(project_frame(base, base) if project_frames else None)
        if initial[1]["ok"] is not True or initial[2]["misses"] != files:
            raise ValueError(f"initial cache observation differs from fixture: {initial!r}")
        current = base
        for seq in range(samples):
            if current is not base:
                buffer = activate(base, current)
                current = base
                if client.check(buffer)[1]["ok"] is not True:
                    raise ValueError("reset to initial source did not check")
            for label, revision in stages.items():
                buffer = activate(revision, current)
                current = revision
                if seq % 2:
                    cold = fresh(compiler, directory, env, buffer)
                    warm = client.check(buffer)
                else:
                    warm = client.check(buffer)
                    cold = fresh(compiler, directory, env, buffer)
                delta = 0 if label == "unchanged" else 1
                expected_ok = label != "stale_signature"
                warm_key = report_key(warm[1])
                if warm_key != report_key(cold[1]) or warm[1]["ok"] is not expected_ok:
                    raise ValueError(f"{label}: stale/incorrect report: {warm!r} vs {cold!r}")
                diagnostic = warm[1].get("diagnostic")
                if not expected_ok and (not isinstance(diagnostic, dict)
                        or diagnostic.get("stage") != "type"
                        or "expected 2, found 1" not in diagnostic.get("message", "")):
                    raise ValueError(f"{label}: expected the stale consumer arity diagnostic: {warm[1]!r}")
                if (warm[2]["misses"], warm[2]["hits"], warm[2]["files"]) != (delta, files-delta, files):
                    raise ValueError(f"{label}: unexpectedly reused or rechecked syntax: {warm[2]!r}")
                for key, value in (("fresh", cold[0]), ("session", warm[0])):
                    timings[label][key].append(value)
                caches[label] = warm[2]
                if project_frames:
                    overlay_reports[label].add(warm_key)
        if project_frames:
            check_discarded_overlay(client, base, stale, overlay_reports)
    finally:
        client.close()
    if project_frames:
        if any((directory / name).read_bytes() != data for name, data in base.items()):
            raise ValueError("project overlay benchmark changed saved source")
        check_saved_oracles(compiler, directory, env, stages, overlay_reports)
    if digest(compiler) != identity["sha256"]:
        raise ValueError("measured compiler changed during the run")
    return {
        "schema": "dur-check-session-measurement/1",
        "compiler": {**identity, "version": version_label},
        "revision_sha256": {label: revision_sha256(revision) for label, revision in stages.items()},
        "modules": files,
        "workers": LARGE_WORKERS if large else modules,
        **({"fixture": "100k-assignment-lines", "assignment_lines": 100_000} if large else {}),
        "source_bytes": sum(map(len, base.values())),
        "source_lines": sum(data.count(b"\n") for data in base.values()),
        "samples": samples,
        **({"mode": "project-overlay-frames", "saved_oracle_revisions": len(stages)} if project_frames else {}),
        "cache": caches,
        "timings_ms": {
            name: {mode: measurement(raw) for mode, raw in values.items()}
            for name, values in timings.items()
        },
        "all_diagnostics_equal": True,
        "stable_release_verified": False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler", type=Path, required=True)
    parser.add_argument("--expected-version", choices=VERSIONS, default=VERSIONS[0],
                        help="require this exact compiler version; defaults to the development binary")
    parser.add_argument("--compiler-commit", help="operator-reported exact commit of the compiler")
    fixture = parser.add_mutually_exclusive_group()
    fixture.add_argument("--modules", type=int)
    fixture.add_argument("--large", action="store_true", help="check 100,000 assignment lines in 51 files")
    parser.add_argument("--project-frames", action="store_true", help="send edits as unsaved buffers")
    parser.add_argument("--samples", type=int, default=20)
    args = parser.parse_args()
    modules = 24 if args.modules is None else args.modules
    if not (4 <= modules <= 32 and 3 <= args.samples <= 41):
        parser.error("modules must be 4..32 and samples 3..41")
    try:
        with tempfile.TemporaryDirectory(prefix="dur-215-check-session-") as tmp:
            report = run(args.compiler.resolve(strict=True), modules, args.samples, Path(tmp),
                         large=args.large, commit=args.compiler_commit, project_frames=args.project_frames,
                         expected_version=args.expected_version)
        print(json.dumps(report, sort_keys=True))
    except (OSError, ValueError, subprocess.SubprocessError) as err:
        print(json.dumps({"error": str(err), "stable_release_verified": False}, sort_keys=True))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
