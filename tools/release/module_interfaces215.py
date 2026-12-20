#!/usr/bin/env python3
"""Exercise the bounded standalone interface CLI; never emit release evidence."""
import argparse
import json
import os
from pathlib import Path
import re
import sys
import tempfile

import preflight214 as p
import stable_spec215 as spec

PROFILE = "module-interfaces-draft"
DOC = spec.ROOT / "docs" / "specification" / "DUR-2.1.5-module-interfaces.md"
FIXTURES = DOC.with_name(DOC.stem + "-cases.json")
PATH = re.compile(r"(?:[a-z][a-z0-9_]*/)*[a-z][a-z0-9_]*\.(?:dur|duri)")
RULE = re.compile(r"DUR-INTERFACE-[A-Z]+")
COMMANDS = {"emit-interface", "verify-interface", "check-with-interfaces", "emit-rust"}


def args_shape(args, expected):
    verb, *sources = args
    if verb == "emit-interface":
        return len(sources) == 1 and sources[0].endswith(".dur")
    if verb == "verify-interface":
        return len(sources) == 2 and sources[0].endswith(".dur") and sources[1].endswith(".duri")
    if verb == "check-with-interfaces":
        # Rejected fixtures may exercise empty, odd and excessive pair counts.
        return (1 <= len(sources) <= 35 and sources[0].endswith(".dur")
                and all(x.endswith(".duri") for x in sources[1:])
                and (expected["exit"] == 1 or 3 <= len(sources) <= 33 and len(sources) % 2 == 1))
    # A checked-only provider is never passed to ordinary emission.
    return (verb == "emit-rust" and len(sources) == 1 and sources[0].endswith(".dur")
            and expected["exit"] == 1)


def inventory(raw, definition):
    p.fields(raw, ("schema", "candidate", "complete", "rules", "cases"), PROFILE)
    p.need(raw["schema"] == PROFILE and raw["candidate"] == spec.VERSION and raw["complete"] is False,
           "expected explicitly partial 2.1.5 module interface inventory")
    rules = raw["rules"]
    ids = re.findall(r"^### `(DUR-INTERFACE-[A-Z]+)`\r?$", definition, re.M)
    p.need(type(rules) is list and all(type(r) is str and RULE.fullmatch(r) for r in rules)
           and ids and len(ids) == len(set(ids)) and len(rules) == len(set(rules))
           and set(ids) == set(rules), "interface rule IDs must match their definitions")
    cases = raw["cases"]
    p.need(type(cases) is list and 1 <= len(cases) <= 128, "invalid interface fixture count")
    seen, observations, verbs = set(), set(), set()
    for case in cases:
        p.fields(case, ("id", "rule", "args", "files", "expected"), "interface fixture")
        ident, rule, args, files, expected = (case[k] for k in ("id", "rule", "args", "files", "expected"))
        p.need(type(ident) is str and re.fullmatch(r"[a-z0-9][a-z0-9-]{0,80}", ident)
               and ident not in seen and rule in rules, "invalid or duplicate interface fixture")
        seen.add(ident)
        p.need(type(files) is dict and 1 <= len(files) <= 40, f"{ident}: invalid input set")
        for path, data in files.items():
            p.need(type(path) is str and len(path) <= 124 and PATH.fullmatch(path),
                   f"{ident}: invalid fixture path")
            p.relative(path)
            p.need(len(spec.contents(data)) <= 65537, f"{ident}: interface fixture file too large")
        p.fields(expected, ("exit", "stdout", "stderr"), "interface observation")
        p.need(type(expected["exit"]) is int and expected["exit"] in (0, 1)
               and all(type(expected[k]) is str and len(expected[k].encode()) <= 24576
                       for k in ("stdout", "stderr"))
               and (expected["stdout"].endswith("\n") and not expected["stderr"] if expected["exit"] == 0
                    else not expected["stdout"] and expected["stderr"].startswith("DUR Next: ")
                    and expected["stderr"].endswith("\n") and "usage:" not in expected["stderr"]),
               f"{ident}: invalid exact observation")
        p.need(type(args) is list and args and all(type(a) is str for a in args)
               and args[0] in COMMANDS and all(a in files for a in args[1:]) and args_shape(args, expected),
               f"{ident}: unsupported fixture command or input path")
        observations.add((rule, expected["exit"]))
        verbs.add(args[0])
    p.need(observations == {(r, x) for r in rules for x in (0, 1)} and verbs == COMMANDS,
           "missing acceptance, rejection or interface boundary command")
    return cases


def execute(compiler, cases):
    with tempfile.TemporaryDirectory(prefix="dur215-module-interfaces-") as name:
        work = Path(name)
        empty = work / "no-toolchain"
        empty.mkdir()
        env = {**os.environ, "PATH": str(empty), "CARGO": str(empty / "cargo"),
               "RUSTC": str(empty / "rustc"), "LC_ALL": "C.UTF-8", "CARGO_NET_OFFLINE": "true"}
        for k in ("DUR_STORAGE_ROOT", "DUR_NET_ADDR", "GH_TOKEN", "GITHUB_TOKEN"):
            env.pop(k, None)
        version = spec.run([compiler, "--version"], work, env)
        p.need(version.returncode == 0 and not version.stderr and version.stdout in
               ((spec.CLI_VERSION + "\n").encode(), (spec.CLI_VERSION + "-dev\n").encode()),
               "expected a DUR Next 2.1.5 development or stable compiler")
        report = []
        for case in cases:
            folder = work / case["id"]
            folder.mkdir()
            for path, data in case["files"].items():
                file = folder / p.relative(path)
                file.parent.mkdir(parents=True, exist_ok=True)
                file.write_bytes(spec.contents(data))
            out = spec.run([compiler, *case["args"]], folder, env)
            wants = case["expected"]
            p.need(out.returncode == wants["exit"] and out.stdout == wants["stdout"].encode()
                   and out.stderr == wants["stderr"].encode(),
                   f"{case['id']}: CLI outcome differs from the fixture, "
                   f"got exit={out.returncode}, stdout={out.stdout[:240]!r}, stderr={out.stderr[:240]!r}")
            observed = {path.relative_to(folder).as_posix() for path in folder.rglob("*")
                        if path.is_file() or path.is_symlink()}
            p.need(observed == case["files"].keys() and all(
                not (folder / path).is_symlink()
                and (folder / path).read_bytes() == spec.contents(data)
                for path, data in case["files"].items()),
                f"{case['id']}: check-only interface CLI changed the input set")
            report.append({"id": case["id"], "rule": case["rule"], "command": case["args"][0], "passed": True,
                           "observation": {"exit": out.returncode, "stdout_sha256": p.digest(out.stdout),
                                           "stderr_sha256": p.digest(out.stderr)}})
        return {"compiler": version.stdout.decode().strip(), "results": report}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler", type=Path, required=True)
    opt = parser.parse_args()
    state = {"profile": PROFILE, "complete": False, "publish_allowed": False}
    try:
        cases = inventory(p.parse(p.read(FIXTURES, p.MAX_JSON)), p.read(DOC, p.MAX_JSON).decode("utf-8"))
        result = execute(opt.compiler.resolve(strict=True), cases)
        print(json.dumps({**state, **result, "passed": True, "cases": len(cases)}, sort_keys=True))
        return 0
    except spec.ERRORS as err:
        print(json.dumps({**state, "passed": False, "error": str(err)}, sort_keys=True))
        return 2


if __name__ == "__main__":
    sys.exit(main())
