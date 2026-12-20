#!/usr/bin/env python3
"""Compare the native scoped IntMap inventory example with an independent model."""
import argparse
import json
import os
from pathlib import Path
import random
import struct
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2]
MIN, MAX = -(1 << 63), (1 << 63) - 1
ENTRY = struct.Struct(">BqB")


def packet(rows):
    return b"I2" + bytes([len(rows)]) + b"".join(ENTRY.pack(*row) for row in rows)


def expected(data, enabled):
    if not enabled:
        return -40
    if data is None:
        return -41
    if len(data) < 3 or data[:2] != b"I2" or data[2] > 64 or len(data) != 3 + 10 * data[2]:
        return -31
    occupied = {}
    for operation, key, amount in ENTRY.iter_unpack(data[3:]):
        if not amount:
            return -32
        if operation not in (0, 1):
            return -33
        final = occupied.get(key, 0) + (amount if operation == 0 else -amount)
        if final < 0:
            return -34
        if final:
            occupied[key] = final
        else:
            occupied.pop(key, None)
    return 1000 * sum(occupied.values()) + len(occupied)


def inputs():
    yield "disabled", False, packet([(0, MIN, 42)])
    yield "missing", True, None
    yield "empty", True, packet([])
    yield "signed-edges", True, packet([(0, MIN, 40), (0, MAX, 2), (1, MIN, 5)])
    yield "remove", True, packet([(0, 999999, 42), (1, 999999, 42)])
    yield "overdraw", True, packet([(0, MAX, 7), (1, MAX, 8)])
    yield "bad-op", True, packet([(2, 0, 1)])
    yield "bad-amount", True, packet([(0, 0, 0)])
    yield "wrong-header", True, b"I1\0"
    yield "truncated", True, packet([(0, -17, 1)])[:-1]
    yield "extra", True, packet([]) + b"x"
    yield "too-many", True, packet([(0, 1, 1)] * 65)
    seed = random.Random(172)
    keys = [MIN, MAX, 0, -1, 1, -631982345602, 9182736451928]
    for index in range(24):
        rows = [(0 if n % 5 else 1, seed.choice(keys), seed.randint(1, 30))
                for n in range(1, seed.randint(2, 64))]
        if index % 4 == 0:
            rows = [(0, key, 255) for key in keys] + rows[:55]
        yield f"seed-{index}", True, packet(rows)


def verify(compiler, cwd):
    env = {**os.environ, "CARGO_NET_OFFLINE": "true"}
    for key in ("DUR_STORAGE_ROOT", "DUR_NET_ADDR", "GH_TOKEN", "GITHUB_TOKEN"):
        env.pop(key, None)
    exe = cwd / ("receipt.exe" if os.name == "nt" else "receipt")
    command = [compiler, "package", "build", "--profile", "speed",
               ROOT / "examples/sparse_inventory215", exe]
    build = subprocess.run(command, cwd=cwd, env=env, capture_output=True, timeout=220)
    if build.returncode or build.stderr or not exe.is_file():
        raise ValueError(f"native package did not build: {build.stderr[-1400:]!r}")
    store = cwd / "store"
    store.mkdir()
    path = store / "inventory"
    observations = []
    for ident, enabled, data in inputs():
        if data is not None:
            path.write_bytes(data)
        else:
            path.unlink(missing_ok=True)
        local = {**env, "DUR_STORAGE_ROOT": str(store)} if enabled else env
        run = subprocess.run([exe], cwd=cwd, env=local, capture_output=True, timeout=15)
        result = expected(data, enabled)
        if run.returncode or run.stderr or run.stdout.replace(b"\r\n", b"\n") != f"{result}\n".encode():
            raise ValueError(f"{ident}: wanted={result}, got={run.stdout!r} {run.stderr!r}")
        if (path.read_bytes() if path.exists() else None) != data:
            raise ValueError(f"{ident}: sample was modified")
        if sorted(p.name for p in store.iterdir()) != ([] if data is None else ["inventory"]):
            raise ValueError(f"{ident}: unexpected side effect beside sample")
        observations.append({"id": ident, "summary": result})
    return observations


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler", required=True, type=Path)
    opt = parser.parse_args()
    state = {"schema": 1, "stable_release_verified": False}
    try:
        with tempfile.TemporaryDirectory(prefix="dur215-sparse-") as folder:
            checked = verify(opt.compiler.resolve(strict=True), Path(folder))
    except (OSError, ValueError, subprocess.SubprocessError) as err:
        print(json.dumps({**state, "passed": False, "error": str(err)}))
        return 2
    print(json.dumps({**state, "passed": True, "cases": len(checked), "results": checked}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
