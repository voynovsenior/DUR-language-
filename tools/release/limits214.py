#!/usr/bin/env python3
"""Check documented DUR 2.1.4-dev input caps through the native CLI, without Cargo."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

FILE_BYTES = 65536
PROJECT_BYTES = 1048576
MAIN = "int main() { return 0; }"
LOAD = "DUR-E-LOAD"


def padded(text, size):
    prefix = text.encode("utf-8")
    if len(prefix) > size:
        raise ValueError("fixture does not fit the requested byte size")
    return prefix + b" " * (size - len(prefix))


def case_inputs():
    # A multibyte comment verifies that the input limit counts bytes, not characters.
    source = "/* π */ " + MAIN
    yield "file-exact", {"main.dur": padded(source, FILE_BYTES)}, None
    yield "file-one-over", {"main.dur": padded(source, FILE_BYTES + 1)}, "source byte limit"
    assignments = "x=0;" * 2496  # 9,984 tokens, one scalar binding.
    code = "int main(){mut int x=0;" + assignments + "return - x;}"  # 16 extra tokens.
    yield "tokens-exact", {"main.dur": code}, None
    yield "tokens-one-over", {"main.dur": code.replace("return -", "return - -")}, "token limit"

    for count, message in ((63, None), (64, "project file limit")):
        files = {f"m{i}.dur": "" for i in range(count)}
        files["main.dur"] = "".join(f"import m{i}; " for i in range(count)) + MAIN
        yield f"files-{count + 1}", files, message

    for count, message in ((128, None), (129, "import limit")):
        yield f"imports-{count}", {"main.dur": "import m; " * count + MAIN, "m.dur": ""}, message

    chain = {f"d{i}.dur": (f"import d{i + 1};" if i < 15 else "") for i in range(1, 16)}
    yield "depth-16", {**chain, "main.dur": "import d1; " + MAIN}, None
    yield "depth-17-cached", {**chain, "main.dur": "import d1; import wrap; " + MAIN,
                             "wrap.dur": "import d1;"}, "import depth limit"

    entry = "".join(f"import s{i}; " for i in range(16)) + MAIN
    files = {f"s{i}.dur": b" " * FILE_BYTES for i in range(15)}
    files["main.dur"] = entry
    remainder = PROJECT_BYTES - 15 * FILE_BYTES - len(entry.encode("utf-8"))
    yield "project-bytes-exact", {**files, "s15.dur": b" " * remainder}, None
    yield "project-bytes-one-over", {**files, "s15.dur": b" " * (remainder + 1)}, "source byte limit"

    yield "expressions-within-limit", {"main.dur": "int main(){return 1" + "+1" * 24 + ";}"}, None
    yield "expressions-depth-limit", {"main.dur": "int main(){return 1" + "+1" * 64 + ";}"}, "expression tree depth limit"


def verify(result, wanted):
    if result.stderr:
        raise ValueError(f"unexpected stderr: {result.stderr[:200]!r}")
    report = json.loads(result.stdout)
    if wanted is None:
        if result.returncode != 0 or report != {"ok": True, "diagnostic": None}:
            raise ValueError(f"expected success, got exit={result.returncode}: {report!r}")
        return
    diag = report.get("diagnostic") if isinstance(report, dict) else None
    if (result.returncode != 1 or not isinstance(report, dict) or report.get("ok") is not False or not isinstance(diag, dict)
            or diag.get("stage") != "load" or diag.get("code") != LOAD
            or diag.get("severity") != "error" or not isinstance(diag.get("message"), str)
            or wanted not in diag["message"]):
        raise ValueError(f"expected {LOAD} ({wanted}), got exit={result.returncode}: {report!r}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler", required=True, type=Path)
    opt = parser.parse_args()
    passed = []
    active = "setup"
    try:
        compiler = opt.compiler.resolve(strict=True)
        with tempfile.TemporaryDirectory(prefix="dur214-limits-") as tmp:
            root = Path(tmp)
            empty = root / "empty-path"
            empty.mkdir()
            env = {k: v for k, v in os.environ.items()
                   if k.upper() not in ("PATH", "CARGO", "RUSTC", "CARGO_HOME", "RUSTUP_HOME",
                                        "DUR_STORAGE_ROOT", "DUR_NET_ADDR")}
            env.update(PATH=str(empty), CARGO=str(empty / "cargo"), RUSTC=str(empty / "rustc"),
                       CARGO_HOME=str(empty / "cargo-home"), RUSTUP_HOME=str(empty / "rustup-home"))
            for active, sources, wanted in case_inputs():
                project = root / active
                project.mkdir()
                for name, data in sources.items():
                    (project / name).write_bytes(data if isinstance(data, bytes) else data.encode("utf-8"))
                out = subprocess.run([compiler, "check-json", "main.dur"], cwd=project, env=env,
                                     capture_output=True, encoding="utf-8", timeout=15, check=False)
                verify(out, wanted)
                passed.append(active)
    except (ValueError, OSError, subprocess.SubprocessError) as err:
        print(json.dumps({"passed": False, "case": active, "error": str(err), "completed": passed}))
        return 1
    print(json.dumps({"passed": True, "cases": len(passed), "completed": passed}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
