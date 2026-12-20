#!/usr/bin/env python3
"""Compare the compiled DUR text counter to UTF-8 byte and scalar counts."""
import argparse
import json
import os
from pathlib import Path
import random
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2]


def sample_cases():
    yield ["bytes", "A🦀", "é"]
    yield ["scalars", "A🦀", "é"]
    yield ["scalars", "e\u0301", "é", " "]
    yield ["bytes", "", "a", "", "🦀"]
    yield ["bytes", "-" * 4097]
    yield ["scalars"] + [""] * 63
    yield ["scalars"] + [""] * 64
    yield ["unknown", "example"]
    yield ["", ""]
    yield []
    rng = random.Random(215)
    for i in range(24):
        values = ["".join(rng.choices("Aø Ω🦀界e\u0301", k=rng.randrange(24)))
                  for _ in range(rng.randrange(12))]
        yield ["bytes" if i % 2 else "scalars", *values]


def model(args):
    lengths = [len(text.encode("utf-8")) for text in args]
    if len(args) > 64 or any(n > 4096 for n in lengths) or sum(lengths) > 65_536:
        return -1
    if not args or args[0] not in ("scalars", "bytes"):
        return -2
    if args[0] == "bytes":
        return sum(lengths[1:])
    return sum(map(len, args[1:]))


def verify(compiler, cwd):
    env = dict(os.environ, CARGO_NET_OFFLINE="true")
    env.pop("DUR_STORAGE_ROOT", None)
    env.pop("DUR_NET_ADDR", None)
    out = cwd / ("count-text.exe" if os.name == "nt" else "count-text")
    build = subprocess.run([compiler, "package", "build", "--profile", "speed",
                            ROOT / "examples" / "count_text215", out], env=env, cwd=cwd,
                           capture_output=True, timeout=220)
    if build.returncode or not out.is_file():
        raise ValueError(f"could not build text counter: {build.stderr[-1600:]!r}")
    checks = []
    for case, args in enumerate(sample_cases()):
        result = subprocess.run([out, *args], env=env, cwd=cwd, capture_output=True,
                                timeout=10)
        value = model(args)
        expected = f"{value}\n".encode()
        # Rust's printed line terminator may be CRLF on a Windows runner.
        if (result.returncode or result.stderr
                or result.stdout.replace(b"\r\n", b"\n") != expected):
            raise ValueError(f"text counter case {case}: expected {expected!r}, "
                             f"status={result.returncode} out={result.stdout!r} "
                             f"error={result.stderr[:1000]!r}")
        checks.append({"id": case, "count": value})
    return checks


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler", required=True, type=Path)
    opt = parser.parse_args()
    state = {"schema": 1, "stable_release_verified": False}
    try:
        with tempfile.TemporaryDirectory(prefix="dur-count-text-") as folder:
            checks = verify(opt.compiler.resolve(strict=True), Path(folder))
    except (ValueError, OSError, subprocess.SubprocessError) as err:
        print(json.dumps({**state, "passed": False, "error": str(err)}, sort_keys=True))
        return 2
    print(json.dumps({**state, "passed": True, "cases": checks}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
