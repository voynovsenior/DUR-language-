#!/usr/bin/env python3
"""Check layout-only formatting on the accepted draft program corpus."""
import argparse
import collections
import json
import os
from pathlib import Path
import subprocess
import tempfile

import native_draft215 as native
import preflight214 as p
import stable_spec215 as spec

ERRORS = spec.ERRORS + (subprocess.TimeoutExpired,)


def call(compiler, args, folder, env, content=None):
    if content is None:
        return subprocess.run([compiler, *args], cwd=folder, env=env, stdin=subprocess.DEVNULL,
                              capture_output=True, timeout=15, check=False)
    return subprocess.run([compiler, *args], cwd=folder, env=env, input=content,
                          capture_output=True, timeout=15, check=False)


def checked(result, operation):
    p.need(result.returncode == 0 and not result.stderr and len(result.stdout) <= 65536,
           f"{operation}: exit {result.returncode}, stderr={result.stderr[:240]!r}")
    return result.stdout


def accepted_tranches(repo, commit):
    for key in sorted(native.TRANCHES):
        stem = f"docs/specification/DUR-2.1.5-{key}"
        definition = p.blob(repo, commit, f"{stem}.md").decode("utf-8")
        cases = p.parse(p.blob(repo, commit, f"{stem}-cases.json"))
        for case in native.tranche(key, cases, definition)["cases"]:
            if case["operation"] != "check-reject" or case["expected"]["stage"] in ("type", "ownership"):
                yield key, case


def diagnose(compiler, args, folder, env, expected):
    out = call(compiler, args, folder, env)
    p.need(out.returncode == 1 and not out.stderr and len(out.stdout) <= 65536,
           "expected a structured rejection")
    report = p.parse(out.stdout)
    p.fields(report, ("ok", "diagnostic"), "formatted rejection")
    p.need(report["ok"] is False, "formatted source unexpectedly accepted")
    issue = report["diagnostic"]
    spec.checker.validate_diagnostic_fields(issue, expected["stage"])
    p.need(issue["severity"] == "error" and issue["message"].replace(chr(92), "/") == expected["message"],
           "formatter changed the expected rejection message")
    snippets = {}
    files = {}
    for location in ("primary", "related"):
        if location not in issue:
            continue
        span = issue[location]
        files[location] = span["file"]
        raw = (folder / span["file"]).read_bytes()
        p.need(span["end"] <= len(raw), "diagnostic location outside the actual source")
        fragment = raw[span["start"]:span["end"]]
        fragment.decode("utf-8")
        if b"\n" not in fragment and b"\r" not in fragment:
            snippets[location] = fragment
    return files, snippets


def verify(compiler, repo, commit, root):
    tools = root / "no-toolchain"
    tools.mkdir()
    env = {"PATH": str(tools), "LC_ALL": "C", "TZ": "UTC", "CARGO_NET_OFFLINE": "true"}
    if "SystemRoot" in os.environ:
        env["SystemRoot"] = os.environ["SystemRoot"]
    totals = collections.Counter()
    by_tranche = collections.Counter()
    for i, (tranche, case) in enumerate(accepted_tranches(repo, commit)):
        directory = root / str(i)
        spec.stage_case(case, directory)
        args = ["check-json", "main.dur"] if case["entry"] == "source" else ["package", "check-json", "."]
        rejected = case["operation"] == "check-reject"
        try:
            if rejected:
                before = diagnose(compiler, args, directory, env, case["expected"])
            for name in sorted(case["files"]):
                source = directory / name
                original = source.read_bytes()
                if not name.endswith(".dur"):
                    continue
                via_file = checked(call(compiler, ["fmt", source], directory, env), "fmt file")
                via_stdin = checked(call(compiler, ["fmt", "--stdin"], directory, env, original),
                                    "fmt stdin")
                p.need(via_file == via_stdin, "file and stdin disagree")
                dirty = checked(call(compiler, ["fmt", "--stdin"], directory, env, b"\t " + original),
                                "fmt deliberately altered first-line indentation")
                p.need(dirty == via_file, "canonical output depends on first-line indentation")
                p.need(source.read_bytes() == original, "formatter modified the input file")
                source.write_bytes(via_file)
                p.need(checked(call(compiler, ["fmt", "--check", source], directory, env),
                               "fmt fixed point") == b"", "unexpected fmt --check stdout")
                totals["files"] += 1
                totals["changed"] += via_file != original
            if rejected:
                after = diagnose(compiler, args, directory, env, case["expected"])
                p.need(before == after, "formatter changed diagnostic file or single-line source range")
                totals["rejected"] += 1
                totals["preserved_spans"] += len(after[1])
            else:
                report = p.parse(checked(call(compiler, args, directory, env), "check formatted"))
                p.need(report == {"ok": True, "diagnostic": None}, "formatted source no longer checks")
        except ERRORS as err:
            raise ValueError(f"{tranche}/{case['id']}: {err}") from err
        totals["programs"] += 1
        by_tranche[tranche] += 1
    p.need(set(by_tranche) == native.TRANCHES.keys(), "missing accepted tranche")
    return {"programs": totals["programs"], "files": totals["files"], "changed": totals["changed"],
            "rejected": totals["rejected"], "preserved_spans": totals["preserved_spans"],
            "tranches": dict(sorted(by_tranche.items()))}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler", required=True, type=Path)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--repo", type=Path, default=spec.ROOT)
    opts = parser.parse_args()
    state = {"schema": 1, "commit": opts.commit, "complete": False, "publish_allowed": False}
    try:
        p.need(p.git(opts.repo, "rev-parse", "--verify", f"{opts.commit}^{{commit}}")
               .decode().strip() == opts.commit, "expected the full fixture commit SHA")
        with tempfile.TemporaryDirectory(prefix="dur215-format-audit-") as directory:
            result = verify(opts.compiler.resolve(strict=True), opts.repo, opts.commit, Path(directory))
    except ERRORS as err:
        print(json.dumps({**state, "passed": False, "error": str(err)}, sort_keys=True))
        return 2
    print(json.dumps({**state, **result, "passed": True}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
