#!/usr/bin/env python3
"""Measure scoped source edits with and without the in-memory DUR syntax cache."""
import argparse
import json
import os
from pathlib import Path
import queue
import subprocess
import tempfile
import threading
import time

from bench import measurement
from edit_workload215 import ENTRY, PROVIDER, make_corpus, no_toolchain, unique, write_revision


def fresh(compiler, cwd, env):
    start = time.perf_counter_ns()
    run = subprocess.run([compiler, "check-json", ENTRY], cwd=cwd, env=env,
                         stdin=subprocess.DEVNULL, capture_output=True, timeout=30)
    elapsed = (time.perf_counter_ns() - start) / 1e6
    reply = json.loads(run.stdout, object_pairs_hook=unique)
    if run.stderr or run.returncode != (0 if reply["ok"] else 1):
        raise ValueError(f"fresh check failed unexpectedly: {run.stderr[:500]!r}")
    return elapsed, reply


class Client:
    def __init__(self, compiler, cwd, env):
        self.process = subprocess.Popen([compiler, "check-session", ENTRY], cwd=cwd, env=env,
                                        stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                        stderr=subprocess.PIPE)
        self.replies = queue.Queue(2)
        self.reader = threading.Thread(target=self._read, daemon=True)
        self.reader.start()

    def _read(self):
        for line in self.process.stdout:
            self.replies.put((time.perf_counter_ns(), line), timeout=30)

    def check(self):
        start = time.perf_counter_ns()
        self.process.stdin.write(b"check\n")
        self.process.stdin.flush()
        try:
            stop, line = self.replies.get(timeout=30)
        except queue.Empty as err:
            raise TimeoutError("check-session did not answer") from err
        result = json.loads(line, object_pairs_hook=unique)
        if set(result) != {"schema", "cache", "report"} or result["schema"] != 1:
            raise ValueError(f"invalid check-session reply: {result!r}")
        return (stop - start) / 1e6, result["report"], result["cache"]

    def close(self):
        self.process.stdin.close()
        try:
            status = self.process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait()
            raise
        self.reader.join(timeout=5)
        stderr = self.process.stderr.read()
        if status or stderr:
            raise ValueError(f"check-session ended with {status}: {stderr[:500]!r}")


STAGES = ("unchanged", "local_body_edit", "stale_signature", "fix_consumer")


def run(compiler, modules, samples, directory):
    base, body, signature = make_corpus(modules)[0]
    stale = {**body, PROVIDER: signature[PROVIDER]}
    stages = dict(zip(STAGES, (base, body, stale, signature)))
    env = no_toolchain(directory / "no-external-tools", os.environ)
    version = subprocess.run([compiler, "--version"], env=env, capture_output=True, timeout=15)
    if version.returncode or version.stdout.strip() != b"DUR Next 2.1.5-dev" or version.stderr:
        raise ValueError("unexpected compiler version")
    write_revision(directory, base, {})
    client = Client(compiler, directory, env)
    timings = {name: {"fresh": [], "session": []} for name in STAGES}
    caches = {}
    files = len(base)
    try:
        initial = client.check()
        if initial[1]["ok"] is not True or initial[2]["misses"] != files:
            raise ValueError(f"initial cache observation differs from fixture: {initial!r}")
        current = base
        for seq in range(samples):
            if current is not base:
                write_revision(directory, base, current)
                current = base
                if client.check()[1]["ok"] is not True:
                    raise ValueError("reset to initial source did not check")
            for label, revision in stages.items():
                write_revision(directory, revision, current)
                current = revision
                if seq % 2:
                    cold = fresh(compiler, directory, env)
                    warm = client.check()
                else:
                    warm = client.check()
                    cold = fresh(compiler, directory, env)
                delta = 0 if label == "unchanged" else 1
                expected_ok = label != "stale_signature"
                if warm[1] != cold[1] or warm[1]["ok"] is not expected_ok:
                    raise ValueError(f"{label}: stale/incorrect report: {warm!r} vs {cold!r}")
                if (warm[2]["misses"], warm[2]["hits"], warm[2]["files"]) != (delta, files-delta, files):
                    raise ValueError(f"{label}: unexpectedly reused or rechecked syntax: {warm[2]!r}")
                for key, value in (("fresh", cold[0]), ("session", warm[0])):
                    timings[label][key].append(value)
                caches[label] = warm[2]
    finally:
        client.close()
    return {
        "schema": "dur-check-session-measurement/1",
        "modules": files,
        "workers": modules,
        "source_bytes": sum(map(len, base.values())),
        "source_lines": sum(data.count(b"\n") for data in base.values()),
        "samples": samples,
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
    parser.add_argument("--modules", type=int, default=24)
    parser.add_argument("--samples", type=int, default=20)
    args = parser.parse_args()
    if not (4 <= args.modules <= 32 and 3 <= args.samples <= 41):
        parser.error("modules must be 4..32 and samples 3..41")
    try:
        with tempfile.TemporaryDirectory(prefix="dur-215-check-session-") as tmp:
            report = run(args.compiler.resolve(strict=True), args.modules, args.samples, Path(tmp))
        print(json.dumps(report, sort_keys=True))
    except (OSError, ValueError, subprocess.SubprocessError) as err:
        print(json.dumps({"error": str(err), "stable_release_verified": False}, sort_keys=True))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
