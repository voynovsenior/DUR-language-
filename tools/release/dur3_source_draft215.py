#!/usr/bin/env python3
"""Check bounded portable source and read-only invocation rules without release attestation."""
import argparse
import json
import os
from pathlib import Path
import re
import struct
import sys
import tempfile

import preflight214 as p
import stable_spec215 as common

PROFILE = "dur3-source-args-draft"
DOC = common.ROOT / "docs" / "specification" / "DUR-2.1.5-dur3-source-args.md"
FIXTURES = DOC.with_name(DOC.stem + "-cases.json")
LEGACY = {"check", "check-flow", "check-loop", "verify", "run-dur2-v1"}
ARGS = "dur3-args-v1"
ORDINARY = "dur3-transaction-v1"
MIN = -(1 << 63)
MAX = (1 << 63) - 1


def slots(value):
    p.need(type(value) is list and len(value) <= 256
           and all(type(n) is int and MIN <= n <= MAX for n in value), "invalid fixture state slots")
    return value


def hex_bytes(value, limit):
    p.need(type(value) is str and 0 < len(value) <= 2 * limit
           and re.fullmatch(r"(?:[a-f0-9]{2})+", value), "invalid fixture hex bytes")
    return bytes.fromhex(value)


def snapshot(values):
    return b"D3S1" + struct.pack("<I", len(values)) + b"".join(struct.pack("<q", n) for n in values)


def args_bytes(value):
    if type(value) is dict:
        p.fields(value, ("hex",), "malformed argument snapshot")
        return hex_bytes(value["hex"], 2056)
    return snapshot(slots(value))


def diagnostic(value):
    return (type(value) is str and value.startswith("DUR: ") and value.endswith("\n")
            and 0 < len(value) <= 512 and "usage:" not in value)


def inventory(raw, definition):
    p.fields(raw, ("schema", "candidate", "complete", "rules", "cases"), PROFILE)
    p.need(raw["schema"] == PROFILE and raw["candidate"] == common.VERSION and raw["complete"] is False,
           "expected an explicitly partial 2.1.5 transaction inventory")
    rules = raw["rules"]
    ids = re.findall(r"^### `(DUR-TRANSACTION-[A-Z]+)`\r?$", definition, re.M)
    p.need(type(rules) is list and all(type(x) is str for x in rules) and ids
           and len(ids) == len(set(ids)) and len(rules) == len(set(rules))
           and set(ids) == set(rules), "transaction rule IDs must match their definitions")
    cases = raw["cases"]
    p.need(type(cases) is list and 1 <= len(cases) <= 96, "invalid transaction fixture count")
    seen, pairs, profiles = set(), set(), set()
    for case in cases:
        p.fields(case, ("id", "rule", "source", "source_error", "wire", "legacy", "steps"), "transaction fixture")
        ident, rule, source = (case[k] for k in ("id", "rule", "source"))
        p.need(type(ident) is str and re.fullmatch(r"[a-z0-9][a-z0-9-]{0,80}", ident)
               and ident not in seen and rule in rules and type(source) is str
               and source.isascii() and 0 < len(source) <= 65536, "invalid or duplicate source fixture")
        seen.add(ident)
        error, wire, legacy, steps = (case[k] for k in ("source_error", "wire", "legacy", "steps"))
        p.need(type(steps) is list and len(steps) <= 32 and type(legacy) is dict
               and all(k in LEGACY and diagnostic(v) for k, v in legacy.items()), "invalid fixture operation")
        if error is not None:
            p.need(diagnostic(error) and wire is None and not steps and set(legacy) <= {"check", "check-flow", "check-loop"},
                   "source rejection cannot execute")
            pairs.add((rule, False))
            continue
        if wire is not None:
            p.need(hex_bytes(wire, 100000).startswith(b"DUR3"), "unexpected compiled wire header")
        pairs.add((rule, True))
        if legacy:
            pairs.add((rule, False))
        previous = None
        for step in steps:
            p.fields(step, ("state", "args", "fuel", "prior", "after", "receipt", "error"), "transaction step")
            initial, args, fuel, prior, after, receipt, error = (step[k] for k in
                ("state", "args", "fuel", "prior", "after", "receipt", "error"))
            state = previous if initial == "previous" else initial
            slots(state)
            p.need(type(fuel) is int and 0 <= fuel <= 1000001, "invalid fixture fuel")
            if args is not None:
                args_bytes(args)
            if prior is not None:
                slots(prior)
            if after is not None:
                slots(after)
            if error is not None:
                p.need(diagnostic(error) and receipt is None and after == prior,
                       "request rejection must not publish")
                pairs.add((rule, False))
            else:
                p.need(type(receipt) is dict, "execution requires a receipt")
                profile = ARGS if args is not None else ORDINARY
                p.need(receipt.get("profile") == profile and type(receipt.get("fuel_used")) is int
                       and 0 <= receipt["fuel_used"] <= fuel, "invalid metered outcome")
                profiles.add(profile)
                if receipt.get("outcome") == "committed":
                    p.need(list(receipt) == ["profile", "outcome", "value", "fuel_used"]
                           and prior is None and after is not None and len(after) == len(state),
                           "commit must publish only its persistent state")
                    value = receipt["value"]
                    if profile == ARGS:
                        p.need(type(value) is str and re.fullmatch(r"0|-?[1-9][0-9]{0,18}", value)
                               and MIN <= int(value) <= MAX, "invalid decimal i64 receipt")
                    else:
                        p.need(type(value) is int and MIN <= value <= MAX, "invalid i64 receipt")
                else:
                    p.need(receipt.get("outcome") == "rolled_back"
                           and list(receipt) == ["profile", "outcome", "trap", "pc", "offset", "fuel_used"]
                           and all(type(receipt[k]) is int and receipt[k] >= 0 for k in ("trap", "pc", "offset"))
                           and receipt["trap"] in (1, 2, 3) and after == prior, "bad rollback fixture")
                    pairs.add((rule, False))
            previous = after if receipt and receipt.get("outcome") == "committed" else None
    p.need(pairs == {(r, x) for r in rules for x in (False, True)} and profiles == {ARGS, ORDINARY},
           "requires positive and negative rules and both explicit execution paths")
    return cases


def command(tool, folder, env, args, stdout, stderr):
    out = common.run([tool, *args], folder, env, timeout=20)
    p.need(out.returncode == int(bool(stderr)) and out.stdout == stdout and out.stderr == stderr,
           f"{folder.name}/{args[0]}: unexpected status/output "
           f"{out.returncode}, {out.stdout[:256]!r}, {out.stderr[:256]!r}")


def unchanged(path, expected):
    if expected is None:
        p.need(not os.path.lexists(path), f"{path.name}: unexpected publication")
    else:
        p.need(p.read(path, len(expected)) == expected, f"{path.name}: unexpected bytes")


def execute(tool, cases):
    with tempfile.TemporaryDirectory(prefix="dur215-tx-source-args-") as name:
        work = Path(name)
        empty = work / "no-toolchain"
        empty.mkdir()
        env = {**os.environ, "PATH": str(empty), "CARGO": str(empty / "cargo"),
               "RUSTC": str(empty / "rustc"), "LC_ALL": "C.UTF-8"}
        for k in ("DUR_STORAGE_ROOT", "DUR_NET_ADDR", "GH_TOKEN", "GITHUB_TOKEN"):
            env.pop(k, None)
        version = common.run([tool, "--suite-version"], work, env)
        p.need(version.returncode == 0 and not version.stderr and version.stdout in
               ((common.VERSION + "\n").encode(), (common.VERSION + "-dev\n").encode()),
               "expected a DUR 2.1.5 development or stable portable compiler")
        report = []
        for case in cases:
            folder = work / case["id"]
            folder.mkdir()
            source = case["source"].encode("ascii")
            (folder / "main.dur").write_bytes(source)
            error = (case["source_error"] or "").encode()
            command(tool, folder, env, ["check-transaction", "main.dur"], b"" if error else b"OK\n", error)
            command(tool, folder, env, ["build-transaction", "main.dur", "program.durb"], b"", error)
            code = folder / "program.durb"
            wire = None if error else p.read(code, 100000)
            if wire is not None:
                p.need(wire.startswith(b"DUR3") and (case["wire"] is None or wire.hex() == case["wire"]),
                       f"{case['id']}: output differs from expected DUR3 wire")
            else:
                unchanged(code, None)
            for verb, stderr in case["legacy"].items():
                target = "main.dur" if verb.startswith("check") else "program.durb"
                command(tool, folder, env, [verb, target], b"", stderr.encode())
            previous = None
            for index, step in enumerate(case["steps"]):
                if step["state"] == "previous":
                    path = previous
                    p.need(path is not None, "replay needs the preceding actual committed path")
                    before = p.read(path, 2056)
                else:
                    path = folder / f"state-{index}.d3s"
                    before = snapshot(step["state"])
                    path.write_bytes(before)
                argv = ["program.durb", path.name]
                args = step["args"]
                if args is not None:
                    apath = folder / f"args-{index}.d3s"
                    raw = args_bytes(args)
                    apath.write_bytes(raw)
                    argv.append(apath.name)
                out = folder / f"out-{index}.d3s"
                if step["prior"] is not None:
                    out.write_bytes(snapshot(step["prior"]))
                argv.extend([out.name, "--fuel", str(step["fuel"])])
                receipt = step["receipt"]
                stdout = b"" if receipt is None else (json.dumps(receipt, separators=(",", ":")) + "\n").encode()
                command(tool, folder, env, ["run-dur3-args-v1" if args is not None else "run-dur3-v1", *argv],
                        stdout, (step["error"] or "").encode())
                unchanged(path, before)
                if args is not None:
                    unchanged(apath, raw)
                unchanged(out, None if step["after"] is None else snapshot(step["after"]))
                previous = out if receipt and receipt["outcome"] == "committed" else None
            unchanged(folder / "main.dur", source)
            unchanged(code, wire)
            report.append({"id": case["id"], "rule": case["rule"], "executions": len(case["steps"]), "passed": True})
        return {"suite": version.stdout.decode().strip(), "results": report}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dur", type=Path, required=True)
    opt = parser.parse_args()
    state = {"profile": PROFILE, "complete": False, "publish_allowed": False}
    try:
        cases = inventory(p.parse(p.read(FIXTURES, p.MAX_JSON)), p.read(DOC, p.MAX_JSON).decode("utf-8"))
        result = execute(opt.dur.resolve(strict=True), cases)
        print(json.dumps({**state, **result, "passed": True, "cases": len(cases)}, sort_keys=True))
        return 0
    except common.ERRORS as err:
        print(json.dumps({**state, "passed": False, "error": str(err)}, sort_keys=True))
        return 2


if __name__ == "__main__":
    sys.exit(main())
