#!/usr/bin/env python3
"""Exercise the gradebook as a user: check, build, run and reject private access."""
import argparse
import itertools
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2]
POINTS = {label: n for n, label in enumerate("FDCBA")}


def expected(grades):
    sizes = [len(g.encode()) for g in grades]
    if len(grades) > 64 or any(n > 4096 for n in sizes) or sum(sizes) > 65536:
        return -1
    if any(g not in POINTS and g != "I" for g in grades):
        return -2
    completed = [POINTS[g] for g in grades if g != "I"]
    return 100 * sum(completed) // len(completed) if completed else -3


def verify(compiler, cwd):
    env = dict(os.environ, CARGO_NET_OFFLINE="true")
    env.pop("DUR_NET_ADDR", None)
    env.pop("DUR_STORAGE_ROOT", None)

    def invoke(args, timeout=30):
        return subprocess.run(args, cwd=cwd, env=env, capture_output=True, timeout=timeout)

    project = cwd / "gradebook"
    shutil.copytree(ROOT / "examples" / "gradebook215", project)
    result = invoke([compiler, "package", "check-json", project])
    if result.returncode or json.loads(result.stdout) != {"ok": True, "diagnostic": None}:
        raise ValueError(f"project check failed: {result!r}")
    binary = cwd / ("average.exe" if os.name == "nt" else "average")
    result = invoke([compiler, "package", "build", project, binary], timeout=240)
    if result.returncode or not binary.is_file():
        raise ValueError(f"build failed: {result.stderr[-1800:]!r}")
    cases = [[], ["A", "B", "B", "I"], ["I"], ["?"], ["A", "b"], [" "],
             ["А"], ["F"] * 64, ["A"] * 65, ["A" * 4097]]
    cases.extend(itertools.product("ABCDFI", repeat=2))
    for case in cases:
        observed = invoke([binary, *case])
        want = f"{expected(case)}\n".encode()
        if (observed.returncode or observed.stderr or
                observed.stdout.replace(b"\r\n", b"\n") != want):
            raise ValueError(f"wrong grade result: {expected(case)}, got {observed!r}")

    (project / "main.dur").write_text(
        'module gradebook scoped;\nimport scale;\nint main() { return scale.points("A"); }\n',
        encoding="utf-8")
    denied = invoke([compiler, "package", "check-json", project])
    report = json.loads(denied.stdout)
    if (denied.returncode == 0 or report["ok"] is not False or
            "private" not in report["diagnostic"]["message"] or
            "points" not in report["diagnostic"]["message"]):
        raise ValueError(f"private scale helper was not diagnosed: {report}")
    return len(cases)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler", type=Path, required=True)
    opt = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="dur-gradebook-") as work:
        count = verify(opt.compiler.resolve(strict=True), Path(work))
    print(json.dumps({"runtime_cases": count, "package_checks": 2, "passed": True,
                      "stable_release_verified": False}, sort_keys=True))


if __name__ == "__main__":
    main()
