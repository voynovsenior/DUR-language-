#!/usr/bin/env python3
"""Verify the typed DUR inventory reference against a separate state model."""
import argparse
import json
import os
from pathlib import Path
import random
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2]


def encode(records):
    return b"I1" + bytes((len(records),)) + bytes(item for row in records for item in row)


def model(enabled, data):
    if not enabled:
        return -40
    if data is None:
        return -41
    if len(data) < 3 or data[:2] != b"I1" or data[2] > 64 or len(data) != 3 + 3 * data[2]:
        return -31
    stock = [0] * 16
    for at in range(3, len(data), 3):
        operation, item, quantity = data[at:at+3]
        if item >= len(stock) or quantity == 0:
            return -32
        if operation == 0:
            stock[item] += quantity
        elif operation != 1:
            return -33
        elif quantity > stock[item]:
            return -34
        else:
            stock[item] -= quantity
    return 1000 * sum(stock) + sum(value > 0 for value in stock)


def cases():
    yield "disabled", False, encode([(0, 0, 42)])
    yield "missing", True, None
    yield "empty", True, encode([])
    yield "mixed", True, encode([(0, 0, 12), (0, 15, 7), (1, 0, 2)])
    yield "cleared", True, encode([(0, 1, 3), (1, 1, 3)])
    yield "overflow-count", True, encode([(0, 1, 1)] * 65)
    yield "max-count", True, encode([(0, 15, 255)] * 64)
    yield "short", True, b"I"
    yield "bad-version", True, b"I2\x00"
    yield "trailing", True, encode([]) + b"x"
    yield "truncated", True, encode([(0, 0, 1)])[:-1]
    yield "wrong-id", True, encode([(0, 16, 5)])
    yield "zero", True, encode([(0, 0, 0)])
    yield "invalid-operation", True, encode([(9, 0, 4)])
    yield "unavailable-stock", True, encode([(0, 1, 2), (1, 1, 3)])
    rng = random.Random(215)
    for i in range(32):
        stock = [0] * 16
        records = []
        for _ in range(rng.randrange(1, 64)):
            item = rng.randrange(16)
            if rng.randrange(2) and stock[item]:
                n = rng.randint(1, min(255, stock[item]))
                stock[item] -= n
                records.append((1, item, n))
            else:
                n = rng.randint(1, 255)
                stock[item] += n
                records.append((0, item, n))
        if i % 4 == 1:
            records.append((1, (i + 1) % 16, 255))
        yield f"family-{i:02}", True, encode(records)


def verify(compiler, root):
    fixture = ROOT / "examples" / "typed_inventory215" / "main.dur"
    env = dict(os.environ, CARGO_NET_OFFLINE="true")
    env.pop("DUR_STORAGE_ROOT", None)
    env.pop("DUR_NET_ADDR", None)
    exe = root / ("inventory.exe" if os.name == "nt" else "inventory")
    built = subprocess.run([compiler, "build", "--profile", "speed", fixture, exe],
                           env=env, cwd=root, capture_output=True, timeout=220)
    if built.returncode or not exe.is_file():
        raise ValueError(f"could not build reference project: {built.stderr[-1600:]!r}")
    store = root / "store"
    store.mkdir()
    path = store / "inventory"
    checks = []
    for name, enabled, data in cases():
        if data is None:
            path.unlink(missing_ok=True)
        else:
            path.write_bytes(data)
        case_env = {**env, "DUR_STORAGE_ROOT": str(store)} if enabled else env
        result = subprocess.run([exe], cwd=root, env=case_env, capture_output=True,
                                timeout=15, encoding="utf-8")
        expected = model(enabled, data)
        if result.returncode or result.stderr or result.stdout != f"{expected}\n":
            raise ValueError(f"{name}: expected {expected}; status={result.returncode} "
                             f"stdout={result.stdout!r} stderr={result.stderr[:1000]!r}")
        if (path.read_bytes() if path.exists() else None) != data or list(store.iterdir()) != (
                [] if data is None else [path]):
            raise ValueError(f"{name}: reference application changed its storage")
        checks.append({"id": name, "summary": expected})
    return checks


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler", required=True, type=Path)
    ns = parser.parse_args()
    state = {"schema": 1, "stable_release_verified": False, "passed": False}
    try:
        with tempfile.TemporaryDirectory(prefix="dur-typed-inventory-") as tmp:
            result = verify(ns.compiler.resolve(strict=True), Path(tmp))
        state.update(passed=True, cases=len(result), results=result)
    except (OSError, ValueError, subprocess.SubprocessError) as err:
        state["error"] = str(err)
    print(json.dumps(state, sort_keys=True))
    return 0 if state["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
