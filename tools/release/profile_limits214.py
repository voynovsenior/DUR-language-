#!/usr/bin/env python3
"""Exercise the documented admission limits on ordinary, bounded public CLI inputs."""
import argparse
import json
from pathlib import Path
import struct
import subprocess
import tempfile


def u32(n):
    return struct.pack("<I", n)


def run(compiler, workspace):
    done = []
    def put(name, data):
        file = workspace / name
        file.write_bytes(data)
        return file

    def execute(name, args, expected=None, output=None, image=None, reject=None):
        call = subprocess.run([compiler, *map(str, args)], capture_output=True, timeout=15)
        if reject is not None:
            ok = call.returncode == 1 and not call.stdout and reject in call.stderr.lower()
        else:
            ok = call.returncode == 0 and not call.stderr and (
                call.stdout in (b"OK\n", b"OK\r\n") if expected is None
                else json.loads(call.stdout) == expected)
        if output is not None:
            ok = ok and (not output.exists() if image is None else output.read_bytes() == image)
        if not ok:
            raise ValueError(f"{name}: {call.returncode}, stdout={call.stdout[:200]!r}, stderr={call.stderr[:200]!r}")
        done.append(name)

    state_records = b"".join(struct.pack("<QQQ", i, 4096 if i == 1 else 0, 0) for i in range(1, 4097))
    state = b"DLS1" + u32(4096) + state_records
    batch = b"DLT1" + u32(4096) + b"".join(struct.pack("<QQQQ", 1, 2, i, 1) for i in range(4096))
    result = state[:8] + struct.pack("<QQQQQQ", 1, 0, 4096, 2, 4096, 0) + state[56:]
    s = put("state.dls", state)
    b = put("batch.dlt", batch)
    out = workspace / "ledger.out"
    execute("ledger-max-accounts-and-transfers", ["ledger-replay", s, b, out], output=out, image=result)
    for name, old, magic, width, second in (
        ("accounts", state, b"DLS1", 24, False), ("transfers", batch, b"DLT1", 32, True)):
        too_many = put("over-" + name, magic + u32(4097) + old[8:] + bytes(width))
        x = workspace / ("reject-" + name)
        execute("ledger-max-plus-one-" + name, ["ledger-replay", s if second else too_many,
                too_many if second else b, x], output=x, reject=b"ledger error 2" if second else b"ledger error 1")
    D3 = "dur3-transaction-v1"
    D2 = "dur2-integer-v1"
    state_bytes = b"D3S1" + u32(256) + b"".join(struct.pack("<q", i) for i in range(256))
    txs = put("state.d3s", state_bytes)
    simple = b"\x07" + u32(255) + b"\x06" + u32(0) + b"\x00"
    prog = put("ok.dur3", b"DUR3" + u32(256) + simple)
    txo = workspace / "maxstate.out"
    execute("dur3-max-state-last-slot", ["run-dur3-v1", prog, txs, txo, "--fuel", 1000000],
            {"profile": D3, "outcome": "committed", "value": 255, "fuel_used": 2}, txo, state_bytes)
    for number, data in enumerate((state_bytes + b"\x00", b"D3S1" + u32(257) + state_bytes[8:] + bytes(8))):
        x = workspace / f"reject-tx-state-{number}"
        execute(f"dur3-over-state-{number}", ["run-dur3-v1", prog, put(f"over{number}", data), x],
                output=x, reject=b"dur3 input too large")
    txempty = put("empty", b"D3S1" + u32(0))
    for magic, profile, cmd, outcome in ((b"DUR2", D2, "run-dur2-v1", "returned"),
                                         (b"DUR3", D3, "run-dur3-v1", "committed")):
        name = magic.decode().lower()
        lit = b"\x01" + struct.pack("<q", 42)
        for inst in (10000, 10001):
            code = put(f"{name}-{inst}", magic + u32(0) + lit * (inst - 1) + b"\x06" + u32(inst - 2) + b"\x00")
            out = workspace / f"{name}-{inst}.out"
            args = [cmd, code] if magic == b"DUR2" else [cmd, code, txempty, out]
            dest = None if magic == b"DUR2" else out
            if inst == 10000:
                execute(f"{name}-max-instructions", [*args, "--fuel", 1000000],
                        {"profile": profile, "outcome": outcome, "value": 42, "fuel_used": 10000},
                        dest, txempty.read_bytes())
            else:
                execute(f"{name}-max-plus-one-instructions", [*args, "--fuel", 1000000],
                        output=dest, reject=b"instruction")
            execute(f"{name}-{inst}-invalid-fuel", [*args, "--fuel", 1000001], reject=b"fuel")
    return done


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler", required=True, type=Path)
    opt = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="dur214-profile-bounds-") as tmp:
        result = run(opt.compiler.resolve(strict=True), Path(tmp))
    print(json.dumps({"passed": True, "cases": len(result), "completed": result}))


if __name__ == "__main__":
    main()
