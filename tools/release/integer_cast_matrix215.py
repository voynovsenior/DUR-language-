#!/usr/bin/env python3
"""Check all ordinary integer cast pairs against independent range arithmetic."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile

from integer_width_oracle215 import WIDTHS, bounds


def type_name(signed, bits):
    return ("int" if signed else "uint") + str(bits)


def program_files(root):
    programs, descriptions = [], []
    for source in WIDTHS:
        lo, hi = bounds(*source)
        src = type_name(*source)
        source_body = ["int main(){"]
        for target in WIDTHS:
            dst = type_name(*target)
            minimum, maximum = bounds(*target)
            points = sorted({n for n in (lo, hi, -1, 0, 1, minimum-1, minimum, maximum, maximum+1)
                             if lo <= n <= hi})
            for value in points:
                descriptions.append((src, dst, value))
                fail = -len(descriptions)
                start = f"{{{src} input={value};"
                if minimum <= value <= maximum:
                    source_body.append(start + f"{dst} want={value};match(cast<{dst}>(input)){{"
                        f"Result::Ok(got)=>{{if(got!=want){{return {fail};}}}},"
                        f"Result::Err(_)=>{{return {fail};}}}}}}")
                else:
                    source_body.append(start + f"match(cast<{dst}>(input)){{"
                        f"Result::Ok(_)=>{{return {fail};}},"
                        f"Result::Err(why)=>{{if(why!=CastError::OutOfRange){{return {fail};}}}}}}}}")
        source_body.append("return 42;}")
        entry = root / (src + ".dur")
        entry.write_text("\n".join(source_body) + "\n", encoding="utf-8")
        programs.append(entry)
    return programs, descriptions


def verify(compiler, cwd):
    env = dict(os.environ, CARGO_NET_OFFLINE="true")
    env.pop("DUR_NET_ADDR", None)
    env.pop("DUR_STORAGE_ROOT", None)
    files, observations = program_files(cwd)
    output = subprocess.run([compiler, "run-batch", "--profile", "speed", *files],
                            cwd=cwd, env=env, encoding="utf-8", capture_output=True,
                            stdin=subprocess.DEVNULL, timeout=360, check=False)
    if output.returncode or output.stderr or output.stdout != "42\n" * len(files):
        failure = next((observations[-int(line) - 1] for line in output.stdout.splitlines()
                        if line.startswith("-") and line[1:].isdigit()
                        and 0 < -int(line) <= len(observations)), None)
        raise ValueError(f"integer cast mismatch: {failure!r}; "
                         f"stdout={output.stdout[:350]!r} stderr={output.stderr[-1600:]!r}")
    return len(files), len(observations)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler", required=True, type=Path)
    opt = parser.parse_args()
    state = {"schema": 1, "stable_release_verified": False}
    try:
        with tempfile.TemporaryDirectory(prefix="dur215-integer-casts-") as directory:
            widths, samples = verify(opt.compiler.resolve(strict=True), Path(directory))
    except (OSError, ValueError, subprocess.SubprocessError) as err:
        print(json.dumps({**state, "passed": False, "error": str(err)}, sort_keys=True))
        return 2
    print(json.dumps({**state, "passed": True, "widths": widths,
                      "pairs": widths * widths, "observations": samples}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
