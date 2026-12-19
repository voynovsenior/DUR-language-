#!/usr/bin/env python3
"""Check bounded DUR2/ledger v1 vectors and emit a canonical, host-neutral evidence report."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
VECTORS = ROOT / "docs" / "specification" / "DUR-CONSENSUS-V1-vectors.json"
PROFILE = "dur-consensus-v1"
REQUIRED_VM_IDS = (
    "vm-literal-return", "vm-zero-fuel", "vm-return-charged",
    "vm-signed-division", "vm-signed-remainder", "vm-add-overflow",
    "vm-fuel-before-arithmetic", "vm-division-by-zero", "vm-remainder-by-zero",
    "vm-min-div-minus-one", "vm-min-rem-minus-one", "vm-back-edge-return",
    "vm-back-edge-fuel", "vm-wire-trailing", "vm-wire-version",
    "vm-wire-uninitialized-slot", "vm-budget-above-limit",
)


REQUIRED_LEDGER_IDS = (
    "ledger-multitransfer-commit", "ledger-empty-batch",
    "ledger-rollback-after-first-transfer", "ledger-rollback-on-overflow",
    "ledger-rollback-on-nonce-overflow", "ledger-repeat-nonce-rejected",
    "ledger-malformed-state", "ledger-malformed-batch",
    "ledger-noncanonical-state", "ledger-noncanonical-batch",
    "ledger-unknown-sender", "ledger-unknown-recipient", "ledger-self-transfer",
)


def need(condition, reason):
    if not condition:
        raise ValueError(reason)


def no_duplicates(pairs):
    obj = {}
    for key, value in pairs:
        need(key not in obj, "duplicate JSON key")
        obj[key] = value
    return obj


def no_constant(_):
    raise ValueError("invalid JSON constant")


def canonical(value):
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("ascii")


def parse(raw):
    return json.loads(raw.decode("utf-8"), object_pairs_hook=no_duplicates, parse_constant=no_constant)


def keys(obj, names):
    need(type(obj) is dict and set(obj) == set(names.split()), "invalid vector fields")


def bounded_file(file, limit):
    with file.open("rb") as stream:
        raw = stream.read(limit + 1)
    need(len(raw) <= limit, "fixture exceeds byte limit")
    return raw


def wire(value, limit):
    need(type(value) is str and 0 < len(value) <= 2 * limit
         and re.fullmatch(r"(?:[a-f0-9]{2})+", value), "invalid wire hex")
    return bytes.fromhex(value)


def integer(value, low, high):
    return type(value) is int and low <= value <= high


def validate_expected(result):
    keys(result, "exit diagnostic result")
    need(type(result["diagnostic"]) is bool and type(result["exit"]) is int,
         "invalid expected outcome")
    if result["exit"] == 1:
        need(result["diagnostic"] and result["result"] is None, "invalid expected rejection")
        return
    need(result["exit"] == 0 and not result["diagnostic"] and type(result["result"]) is dict,
         "invalid expected successful report")


def validate_vm(case):
    keys(case, "id wire_hex fuel expected")
    wire(case["wire_hex"], 100000)
    need(integer(case["fuel"], 0, 1_000_001), "invalid vector fuel")
    expected = case["expected"]
    need(type(expected) is dict, "invalid expected outcome")
    if expected.get("exit") == 1:
        keys(expected, "exit diagnostic result rejection")
        need(expected["rejection"] in ("wire", "fuel-limit"), "unknown rejection class")
        validate_expected({key: value for key, value in expected.items() if key != "rejection"})
        return
    validate_expected(expected)
    item = expected["result"]
    need(item.get("profile") == "dur2-integer-v1" and integer(item.get("fuel_used"), 0, case["fuel"]),
         "invalid expected DUR2 profile or fuel")
    if item.get("outcome") == "returned":
        keys(item, "profile outcome value fuel_used")
        need(integer(item["value"], -(1 << 63), (1 << 63) - 1), "invalid expected integer")
    else:
        keys(item, "profile outcome trap pc offset fuel_used")
        need(item["outcome"] == "trapped" and integer(item["trap"], 1, 3)
             and integer(item["pc"], 0, 9999) and integer(item["offset"], 8, 99999),
             "invalid expected DUR2 trap")


def validate_ledger(case):
    keys(case, "id state_hex batch_hex expected")
    wire(case["state_hex"], 8 + 4096 * 24)
    wire(case["batch_hex"], 8 + 4096 * 32)
    result = case["expected"]
    keys(result, "exit ok_line error state_in_hex_after batch_hex_after state_out_hex")
    need(result["state_in_hex_after"] == case["state_hex"] and
         result["batch_hex_after"] == case["batch_hex"],
         "ledger vector must preserve both inputs")
    if result["error"] is None:
        need(type(result["exit"]) is int and result["exit"] == 0 and result["ok_line"] is True,
             "expected ordinary successful ledger commit")
        wire(result["state_out_hex"], 8 + 4096 * 24)
    else:
        keys(result["error"], "code transaction")
        tx = result["error"]["transaction"]
        need(integer(result["error"]["code"], 1, 11) and (tx is None or integer(tx, 0, 4095)),
             "invalid expected ledger diagnostic")
        need(type(result["exit"]) is int and result["exit"] == 1 and result["ok_line"] is False
             and result["state_out_hex"] is None, "expected ledger rollback")


def load_vectors():
    table = parse(bounded_file(VECTORS, 65536))
    keys(table, "schema profile vm_profile vm_cases ledger_profile ledger_cases")
    need(type(table["schema"]) is int and table["schema"] == 1 and table["profile"] == PROFILE,
         "invalid vector schema or profile")
    need(type(table["vm_cases"]) is list and all(type(case) is dict for case in table["vm_cases"])
         and tuple(case.get("id") for case in table["vm_cases"]) == REQUIRED_VM_IDS,
         "unexpected VM case IDs or order")
    for case in table["vm_cases"]:
        validate_vm(case)
    need(type(table["ledger_cases"]) is list and all(type(case) is dict for case in table["ledger_cases"])
         and tuple(case.get("id") for case in table["ledger_cases"]) == REQUIRED_LEDGER_IDS,
         "unexpected ledger case IDs or order")
    for case in table["ledger_cases"]:
        validate_ledger(case)
    return table


def invoke(argv, work, env):
    proc = subprocess.run([str(x) for x in argv], cwd=work, env=env, capture_output=True,
                          timeout=20, check=False)
    if len(proc.stdout) > 65536 or len(proc.stderr) > 65536:
        return {"error": "output_limit"}
    result = None
    if proc.stdout:
        try:
            result = parse(proc.stdout)
            need(type(result) is dict, "structured object required")
            canonical(result)
        except (ValueError, RecursionError):
            return {"error": "invalid_stdout", "exit": proc.returncode, "diagnostic": bool(proc.stderr)}
    observed = {"exit": proc.returncode, "diagnostic": bool(proc.stderr), "result": result}
    if proc.returncode == 1 and not proc.stdout:
        if re.fullmatch(rb"DUR: byte [0-9]+: [^\r\n]+\n", proc.stderr):
            observed["rejection"] = "wire"
        elif proc.stderr == b"DUR: execution fuel limit\n":
            observed["rejection"] = "fuel-limit"
    return observed


def vm_case(case, dur, work, env):
    file = work / "vector.durb"
    file.write_bytes(wire(case["wire_hex"], 100000))
    observed = invoke([dur, "run-dur2-v1", file, "--fuel", case["fuel"]], work, env)
    if "error" in observed:
        return observed
    try:
        # Keep unexpected paths/strings/fields from a bad CLI out of a
        # report that is supposed to contain only normative data.
        validate_vm({**case, "expected": observed})
    except ValueError:
        return {"error": "invalid_vm_contract", "exit": observed["exit"], "diagnostic": observed["diagnostic"]}
    return observed


def ledger_case(case, ledger, work, env):
    initial, batch, output = work / "input.dls", work / "input.dlt", work / "output.dls"
    state_limit, batch_limit = 8 + 4096 * 24, 8 + 4096 * 32
    initial.write_bytes(wire(case["state_hex"], state_limit))
    batch.write_bytes(wire(case["batch_hex"], batch_limit))
    proc = subprocess.run([str(x) for x in (ledger, "ledger-replay", initial, batch, output)],
                          cwd=work, env=env, capture_output=True, timeout=20, check=False)
    if len(proc.stdout) > 65536 or len(proc.stderr) > 65536:
        return {"error": "output_limit"}
    match = re.fullmatch(rb"DUR: ledger error ([1-9][0-9]?)(?: tx=([0-9]{1,4}))?\n", proc.stderr)
    report = {
        "exit": proc.returncode,
        "ok_line": proc.stdout == b"OK\n",
        "error": ({"code": int(match[1]), "transaction": None if match[2] is None else int(match[2])}
                  if match is not None else None),
        "state_in_hex_after": bounded_file(initial, state_limit).hex() if initial.is_file() else None,
        "batch_hex_after": bounded_file(batch, batch_limit).hex() if batch.is_file() else None,
        "state_out_hex": bounded_file(output, state_limit).hex() if output.is_file() else None,
    }
    if (proc.stdout not in (b"", b"OK\n")
            or proc.stderr and match is None or proc.returncode == 0 and proc.stderr
            or initial.is_symlink() or batch.is_symlink()
            or (os.path.lexists(output) and (output.is_symlink() or not output.is_file()))):
        report["invalid_io"] = True
    return report


def record(case, perform):
    try:
        observed = perform()
        passed = canonical(observed) == canonical(case["expected"])
    except subprocess.TimeoutExpired:
        observed, passed = {"error": "timeout"}, False
    except (OSError, ValueError):
        observed, passed = {"error": "runner_failure"}, False
    return {"id": case["id"], "passed": passed, "observed": observed}


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--dur", type=Path, required=True)
    cli.add_argument("--ledger", type=Path)
    cli.add_argument("--commit", required=True, help="exact 40-hex source commit common to all runners")
    cli.add_argument("--output", type=Path, help="write the same canonical bytes to a new file")
    opt = cli.parse_args(argv)
    if not re.fullmatch(r"[a-f0-9]{40}", opt.commit):
        cli.error("--commit must be exactly 40 lowercase hex digits")
    report = {"schema": 1, "profile": PROFILE, "commit": opt.commit, "passed": False, "cases": []}
    try:
        table = load_vectors()
        dur = opt.dur.resolve(strict=True)
        ledger = opt.ledger.resolve(strict=True) if opt.ledger else dur
        env = os.environ.copy()
        env["LC_ALL"] = "C"
        env["CARGO_NET_OFFLINE"] = "true"
        for key in ("DUR_STORAGE_ROOT", "DUR_NET_ADDR"):
            env.pop(key, None)
        with tempfile.TemporaryDirectory(prefix="dur-consensus-v1-") as name:
            root = Path(name)
            for case in table["vm_cases"]:
                work = root / case["id"]
                work.mkdir()
                report["cases"].append(record(case, lambda: vm_case(case, dur, work, env)))
            for case in table["ledger_cases"]:
                work = root / case["id"]
                work.mkdir()
                report["cases"].append(record(case, lambda: ledger_case(case, ledger, work, env)))
        report["passed"] = all(case["passed"] for case in report["cases"])
        code = 0 if report["passed"] else 1
    except (OSError, ValueError, RecursionError):
        report["error"], code = "setup_failure", 2
    raw = canonical(report) + b"\n"
    if opt.output:
        try:
            with opt.output.open("xb") as stream:
                stream.write(raw)
        except OSError:
            cli.error("could not write a new report file")
    sys.stdout.buffer.write(raw)
    return code


if __name__ == "__main__":
    sys.exit(main())
