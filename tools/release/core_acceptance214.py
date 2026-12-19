#!/usr/bin/env python3
"""Real CLI evidence for the bounded DUR3 transactional profile."""
import argparse
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

import consensus214 as codec
import transaction_source214 as source

VECTORS = codec.ROOT / "docs" / "specification" / "DUR-TRANSACTION-V1-vectors.json"
PROFILE = "dur3-transaction-v1"
WIRE_CASES = (
    "tx-commit-from-caller-slot", "tx-fuel-before-return-rolls-back", "tx-zero-fuel-does-not-write",
    "tx-division-trap-after-scratch-write", "tx-overflow-after-scratch-write",
    "tx-wrong-slot-count-rejected", "tx-trailing-state-rejected",
    "tx-trailing-program-rejected", "tx-never-overwrites-existing-output",
)
REQUIRED_TX = WIRE_CASES + source.SOURCE_IDS
REJECTIONS = ("invalid-state", "invalid-program", "publish-conflict")
WIRE_MAX = 100_000
STATE_MAX = 8 + 8 * 256
# One malformed trailing byte is included intentionally.
STATE_VECTOR_MAX = STATE_MAX + 1


def expected_struct(expected, fuel):
    codec.keys(expected, "exit result rejection input_hex_after output_hex_after")
    codec.wire(expected["input_hex_after"], STATE_VECTOR_MAX)
    if expected["output_hex_after"] is not None:
        codec.wire(expected["output_hex_after"], STATE_MAX)
    codec.need(type(expected["exit"]) is int and expected["exit"] in (0, 1),
               "invalid expected exit code")
    item = expected["result"]
    if expected["exit"] == 1:
        codec.need(item is None and expected["rejection"] in REJECTIONS, "invalid expected rejection")
        return
    codec.need(expected["rejection"] is None and type(item) is dict and item.get("profile") == PROFILE
               and codec.integer(item.get("fuel_used"), 0, fuel), "invalid expected transaction result")
    if item.get("outcome") == "committed":
        codec.keys(item, "profile outcome value fuel_used")
        codec.need(codec.integer(item["value"], -(1 << 63), (1 << 63) - 1), "invalid expected return integer")
    else:
        codec.keys(item, "profile outcome trap pc offset fuel_used")
        codec.need(item["outcome"] == "rolled_back" and codec.integer(item["trap"], 1, 3)
                   and codec.integer(item["pc"], 0, 9999) and codec.integer(item["offset"], 8, 99999),
                   "invalid expected transactional trap")


def load_vectors():
    table = codec.parse(codec.bounded_file(VECTORS, 65536))
    codec.keys(table, "schema profile wire_magic_hex state_magic_hex state_max_slots wire_byte_order cases")
    codec.need(type(table["schema"]) is int and table["schema"] == 1 and table["profile"] == PROFILE
               and table["wire_magic_hex"] == "44555233" and table["state_magic_hex"] == "44335331"
               and type(table["state_max_slots"]) is int and table["state_max_slots"] == 256
               and table["wire_byte_order"] == "little", "invalid transactional profile metadata")
    cases = table["cases"]
    codec.need(type(cases) is list and all(type(x) is dict for x in cases)
               and tuple(x.get("id") for x in cases) == WIRE_CASES,
               "transaction case IDs omitted or reordered")
    for test in cases:
        codec.keys(test, "id program_hex before_hex output_initial_hex fuel expected")
        codec.wire(test["program_hex"], WIRE_MAX)
        codec.wire(test["before_hex"], STATE_VECTOR_MAX)
        before_output = test["output_initial_hex"]
        if before_output is not None:
            codec.wire(before_output, STATE_MAX)
        codec.need(codec.integer(test["fuel"], 0, 1_000_000), "invalid fuel vector")
        expected = test["expected"]
        expected_struct(expected, test["fuel"])
        codec.need(expected["input_hex_after"] == test["before_hex"], "input snapshot must stay unchanged")
        result = expected["result"]
        if result is None or result["outcome"] == "rolled_back":
            codec.need(expected["output_hex_after"] == before_output, "failed transaction cannot publish output")
        else:
            codec.need(before_output is None and expected["output_hex_after"] is not None,
                       "successful transaction must publish a new output")
    return cases


def normalize_rejection(stderr):
    text = stderr.lower()
    if not text.startswith(b"dur: ") or text.startswith(b"dur: usage"):
        return "unexpected-diagnostic"
    if b"already exists" in text or b"would overwrite" in text or b"file exists" in text:
        return "publish-conflict"
    if b"dur3 state" in text or re.match(rb"dur: expected [0-9]+ state slots,", text):
        return "invalid-state"
    if b"bytecode" in text or re.match(rb"dur: byte [0-9]+:", text):
        return "invalid-program"
    return "unexpected-diagnostic"


def tx_case(test, dur, work, env):
    code, initial, output = (work / name for name in ("program.durb", "input.d3s", "output.d3s"))
    code.write_bytes(codec.wire(test["program_hex"], WIRE_MAX))
    initial.write_bytes(codec.wire(test["before_hex"], STATE_VECTOR_MAX))
    if test["output_initial_hex"] is not None:
        output.write_bytes(codec.wire(test["output_initial_hex"], STATE_MAX))
    return observe_tx(code, initial, output, test["fuel"], dur, work, env)


def observe_tx(code, initial, output, fuel, dur, work, env):
    argv = [dur, "run-dur3-v1", code, initial, output, "--fuel", fuel]
    result = subprocess.run([str(x) for x in argv], cwd=work, env=env, capture_output=True,
                            timeout=20, check=False)
    if len(result.stdout) > 65536 or len(result.stderr) > 65536:
        return {"error": "output_limit"}
    if initial.is_symlink() or not initial.is_file() or (os.path.lexists(output) and
            (output.is_symlink() or not output.is_file())):
        return {"error": "invalid_state_file"}
    report = {
        "exit": result.returncode,
        "result": None,
        "rejection": None,
        "input_hex_after": codec.bounded_file(initial, STATE_VECTOR_MAX).hex() if initial.is_file() else None,
        "output_hex_after": codec.bounded_file(output, STATE_MAX).hex() if output.is_file() else None,
    }
    try:
        if result.returncode == 0 and not result.stderr:
            report["result"] = codec.parse(result.stdout)
        elif result.returncode == 1 and not result.stdout:
            report["rejection"] = normalize_rejection(result.stderr)
        expected_struct(report, fuel)
    except (ValueError, RecursionError):
        report["result"] = None
        report["error"] = "invalid_transaction_contract"
    return report


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--dur", type=Path, required=True, help="DUR binary with the transaction-source compiler and run-dur3-v1")
    cli.add_argument("--commit", required=True, help="exact source SHA from the candidate build")
    cli.add_argument("--output", type=Path, help="write the same canonical bytes to a new file")
    opt = cli.parse_args(argv)
    if not re.fullmatch(r"[a-f0-9]{40}", opt.commit):
        cli.error("--commit must be exactly 40 lowercase hex digits")
    report = {"schema": 1, "profile": PROFILE, "commit": opt.commit, "passed": False, "cases": []}
    try:
        cases = load_vectors()
        dur = opt.dur.resolve(strict=True)
        env = os.environ.copy()
        env["LC_ALL"] = "C"
        env["CARGO_NET_OFFLINE"] = "true"
        for key in ("DUR_STORAGE_ROOT", "DUR_NET_ADDR"):
            env.pop(key, None)
        with tempfile.TemporaryDirectory(prefix="dur-bounded-core-v1-") as name:
            root = Path(name)
            for test in cases:
                work = root / test["id"]
                work.mkdir()
                report["cases"].append(codec.record(test, lambda: tx_case(test, dur, work, env)))
            for test in source.vectors():
                work = root / test["id"]
                work.mkdir()
                report["cases"].append(codec.record(test, lambda: source.observed(test, dur, work, env, observe_tx)))
        codec.need(tuple(c["id"] for c in report["cases"]) == REQUIRED_TX, "incomplete evidence inventory")
        report["passed"] = all(case["passed"] for case in report["cases"])
        code = 0 if report["passed"] else 1
    except (ValueError, OSError, RecursionError):
        report["error"], code = "setup_failure", 2
    raw = codec.canonical(report) + b"\n"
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
