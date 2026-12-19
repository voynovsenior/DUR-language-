#!/usr/bin/env python3
"""Check all complete DUR examples in this book using the release's real dur CLI."""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parent
START = re.compile(r'^\s*```(dur|dur-fail)\s*$')
MARKER = re.compile(r'^\s*<!--\s*(expect|fail)\s*:\s*(-?\d+|check|build|run)\s*-->\s*$')
END = re.compile(r'^\s*```\s*$')


def samples(path: Path):
    lines = path.read_text(encoding="utf-8").splitlines()
    marker = None
    i = 0
    count = 0
    while i < len(lines):
        line = lines[i]
        m = MARKER.fullmatch(line)
        if m:
            marker = (m[1], m[2])
        elif (fence := START.fullmatch(line)):
            first = i + 1
            body = []
            i += 1
            while i < len(lines) and not END.fullmatch(lines[i]):
                body.append(lines[i])
                i += 1
            if i == len(lines):
                raise ValueError(f"{path}:{first}: unclosed fence")
            count += 1
            if fence[1] == "dur":
                if not marker or marker[0] != "expect" or not re.fullmatch(r"-?\d+", marker[1]):
                    raise ValueError(f"{path}:{first}: add <!-- expect: INTEGER --> above the example")
                stage, expected = None, marker[1]
            else:
                stage = marker[1] if marker and marker[0] == "fail" else "check"
                if stage not in ("check", "build", "run"):
                    raise ValueError(f"{path}:{first}: invalid failure stage {stage}")
                expected = None
            yield first, count, "\n".join(body) + "\n", stage, expected
            marker = None
        elif line.strip():
            marker = None
        i += 1


def invoke(compiler: Path, args: list[str], cwd: Path):
    return subprocess.run([str(compiler), *args], cwd=cwd, stdin=subprocess.DEVNULL,
                          capture_output=True, text=True, encoding="utf-8",
                          errors="replace", timeout=10)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("compiler", type=Path, help="path to dur or dur.exe")
    parser.add_argument("--examples-zip", type=Path, help="also export runnable examples")
    args = parser.parse_args()
    compiler = args.compiler.resolve(strict=True)
    total = good = bad = 0
    failures = []
    zipped = []
    for path in sorted(ROOT.glob("[0-9][0-9]-*.md")):
        for line, count, source, failure_stage, expected in samples(path):
            label = f"{path.name}:{line}"
            total += 1
            with tempfile.TemporaryDirectory(prefix="dur-book-") as tmp:
                folder = Path(tmp)
                (folder / "test.dur").write_text(source, encoding="utf-8")
                for stage, argv in (
                    ("check", ["check", "test.dur"]),
                    ("build", ["build", "test.dur", "test.durb"]),
                    ("run", ["run", "test.durb"]),
                ):
                    result = invoke(compiler, argv, folder)
                    if stage == failure_stage:
                        if result.returncode == 0:
                            failures.append(f"{label} {stage}: expected a failure")
                        else:
                            bad += 1
                        break
                    if result.returncode:
                        failures.append(f"{label} {stage}: {result.stderr.strip()}")
                        break
                    if stage == "run":
                        if result.stdout.strip() != expected:
                            failures.append(f"{label}: expected {expected}, got {result.stdout.strip()!r}")
                        else:
                            good += 1
                            zipped.append((f"{path.stem}-{count:02}.dur", source, expected, label))
    if not total:
        raise SystemExit("No examples found")
    print(f"{good} runnable examples passed; {bad} intentional failures passed; {total} total")
    if failures:
        print("\n".join(failures), file=sys.stderr)
        return 1
    if args.examples_zip:
        with ZipFile(args.examples_zip, "w", ZIP_DEFLATED) as z:
            notes = ["DUR с нуля · запускаемые примеры", "",
                     "Откройте любой .dur в DUR Studio и нажмите «Запустить».",
                     "Файл и число ниже соответствуют проверке из Markdown-источника книги.", "",
                     "Имя файла | Результат | Источник"]
            for name, source, expected, label in zipped:
                notes.append(f"{name} | {expected} | {label}")
                z.writestr(name, source)
            z.writestr("START-HERE.txt", "\n".join(notes) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
