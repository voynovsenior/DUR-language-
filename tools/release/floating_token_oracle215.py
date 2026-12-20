#!/usr/bin/env python3
"""Check the draft decimal-token grammar in both finite ordinary contexts."""
import argparse
from itertools import product
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile


# This expression is a transcription of the EBNF, not the compiler's
# token source. Leading minus belongs to the expression, not the token.
TOKEN = re.compile(r"[0-9]+(?:\.[0-9]+(?:[eE][+-]?[0-9]+)?|[eE][+-]?[0-9]+)")


def admitted_spelling(text):
    return TOKEN.fullmatch(text.removeprefix("-")) is not None


def spellings():
    fragments = ("", ".", ".0", ".007", "._1", ".1_0", "..2")
    exponents = ("", "e", "E+", "e-", "e0", "E+01", "e-2", "E_1", "e+_1", "E1_2")
    candidates = {
        sign + stem + fragment + exponent
        for sign, stem, fragment, exponent in product(
            ("", "-"), ("0", "003", "12"), fragments, exponents
        )
        if fragment or exponent
    }
    candidates.update((
        ".5", "-.5", "+1.25", "0x1.2", "0b1.0", "0o3.25", "1_2.0",
        "1.25u", "1e1f32", "1.0.2", "1 /* gap */ .0",
        "1.0 /* gap */ e1", "1.0e /* gap */ +1", "١.٣",
    ))
    return sorted(candidates)


def cases():
    rows = [(width, token, admitted_spelling(token))
            for width in ("float32", "float64") for token in spellings()]
    # These are grammatical tokens whose numeric range admission differs.
    rows += [
        ("float32", "3.4e38", True),
        ("float32", "3.5e38", False),
        ("float64", "3.5e38", True),
        ("float64", "1.7e308", True),
        ("float64", "1.8e308", False),
        ("float64", "-1.8e308", False),
    ]
    return rows


def run(compiler):
    env = dict(os.environ, PATH="")
    fixtures = cases()
    with tempfile.TemporaryDirectory(prefix="dur-float-grammar-") as directory:
        root = Path(directory)
        for start in range(0, len(fixtures), 32):
            batch = fixtures[start:start + 32]
            names = []
            for index, (width, spelling, _) in enumerate(batch):
                name = f"case-{index}.dur"
                (root / name).write_bytes(
                    f"int main(){{const {width} n={spelling};return 42;}}\n".encode("utf-8")
                )
                names.append(name)
            proc = subprocess.run([compiler, "check-batch-json", *names], env=env, cwd=root,
                                  capture_output=True, timeout=15)
            expected = all(accepted for _, _, accepted in batch)
            if proc.returncode != int(not expected) or proc.stderr:
                raise ValueError(f"batch {start}: unexpected CLI status or stderr")
            data = json.loads(proc.stdout)
            if (type(data) is not dict or type(data.get("schema")) is not int
                    or data["schema"] != 1 or data.get("ok") is not expected
                    or type(data.get("reports")) is not list
                    or len(data["reports"]) != len(batch)):
                raise ValueError(f"batch {start}: malformed check response")
            for (width, spelling, accepted), result in zip(batch, data["reports"], strict=True):
                if (type(result) is not dict or result.get("ok") is not accepted
                        or (accepted and result != {"ok": True, "diagnostic": None})
                        or (not accepted and not isinstance(result.get("diagnostic"), dict))):
                    raise ValueError(f"{width} {spelling!r}: acceptance differs: {result}")
    print(json.dumps({"cases": len(fixtures),
                      "accepted": sum(accepted for _, _, accepted in fixtures),
                      "rejected": sum(not accepted for _, _, accepted in fixtures)}))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler", type=Path, required=True)
    args = parser.parse_args()
    try:
        run(str(args.compiler.resolve(strict=True)))
    except (OSError, ValueError, subprocess.SubprocessError) as err:
        parser.exit(1, f"floating token grammar refused: {err}\n")


if __name__ == "__main__":
    main()
