#!/usr/bin/env python3
"""Compare hosted DUR Unicode conversions with Python's strict Unicode codec."""
import argparse
import json
import os
from pathlib import Path
import random
import subprocess
import tempfile


SEED = 2150202
CHUNK = 48
INVALID = "!none"
RENDER = """
void show(Option<string> result){
    match(result){
        Option::Some(text)=>{int written=print_text(bytes_to_hex(bytes_from_utf8(text)));},
        Option::None=>{int written=print_text("!none");}
    }
}
void show_char(Option<char> result){
    match(result){
        Option::Some(scalar)=>{int written=print_text(int_to_decimal_text(char_code_point(scalar)));},
        Option::None=>{int written=print_text("!none");}
    }
}
"""


def typed_text_cases(rng):
    values = ["", "\x00", "é", "e\u0301", "A🦀\x00\U0010ffff"]
    for _ in range(24):
        values.append("".join(
            chr(rng.choice((rng.randrange(0xd800), rng.randrange(0xe000, 0x110000))))
            for _ in range(rng.randrange(1, 9))
        ))

    for text in values:
        size = len(text)
        spelling = '"' + "".join(f"\\u{{{ord(c):x}}}" for c in text) + '"'
        for at in sorted({-1, 0, size - 1, size, size + 1, (1 << 63) - 1}):
            expected = str(ord(text[at])) if 0 <= at < size else INVALID
            yield ("typed_char", (text, at), f"try_text_char_at({spelling},{at})", expected)
        for start, end in sorted({(0, size), (0, 0), (size, size), (1, size),
                                  (-1, 0), (0, size + 1), (size, 0),
                                  (size + 1, size + 1), ((1 << 63) - 1, (1 << 63) - 1)}):
            expected = text[start:end].encode().hex() if 0 <= start <= end <= size else INVALID
            yield ("typed_substring", (text, start, end),
                   f"try_text_scalar_slice({spelling},{start},{end})", expected)


def host_cases():
    rng = random.Random(SEED)
    values = [b"", b"\x00", b"\xef\xbb\xbf", b"\xf4\x8f\xbf\xbf",
              b"\xed\xa0\x80", b"\xc0\x80", b"\xf4\x90\x80\x80", b"\xf0\x9f"]
    for _ in range(120):
        values.append(bytes(rng.getrandbits(8) for _ in range(rng.randrange(1, 13))))
        point = rng.choice((rng.randrange(0xd800), rng.randrange(0xe000, 0x110000)))
        encoded = chr(point).encode()
        values.extend((encoded, encoded[:-1], b"abc" + encoded + b"\x00"))
    for data in values:
        try:
            expected = data.decode("utf-8", errors="strict").encode().hex()
        except UnicodeDecodeError:
            expected = INVALID
        yield "utf8", data.hex(), f'try_bytes_to_utf8(bytes_from_hex("{data.hex()}"))', expected

    points = [-(1 << 63), -1, 0, 0x7f, 0x80, 0x7ff, 0x800, 0xd7ff, 0xd800,
              0xdfff, 0xe000, 0xfffe, 0xfeff, 0x10000, 0x10ffff, 0x110000,
              1 << 32, (1 << 63) - 1]
    points.extend(rng.randrange(-2048, 0x121000) for _ in range(120))
    points.extend(rng.randrange(0xd800, 0xe000) for _ in range(24))
    for value in points:
        try:
            expected = chr(value).encode("utf-8", errors="strict").hex()
        except (ValueError, OverflowError, UnicodeEncodeError):
            expected = INVALID
        yield "code_point", value, f"try_code_point_to_text({value})", expected

    yield from typed_text_cases(rng)


def verify(compiler, cwd):
    rows = list(host_cases())
    files, want = [], []
    for i in range(0, len(rows), CHUNK):
        batch = rows[i:i + CHUNK]
        script = cwd / f"unicode{len(files)}.dur"
        calls = "\n".join(
            f"    {'show_char' if kind == 'typed_char' else 'show'}({expr});"
            for kind, _, expr, _ in batch
        )
        script.write_text(RENDER + "int main(){\n" + calls + "\n    return 0;\n}\n", encoding="utf-8")
        files.append(script)
        want.extend(expected for _, _, _, expected in batch)
        want.append("0")
    env = {**os.environ, "CARGO_NET_OFFLINE": "true"}
    result = subprocess.run([compiler, "run-batch", "--profile", "speed", *files], env=env, cwd=cwd,
                            capture_output=True, text=True, encoding="utf-8",
                            stdin=subprocess.DEVNULL, timeout=360, check=False)
    if result.returncode or result.stderr:
        raise ValueError(f"native run failed: {result.stderr[-1600:]}")
    actual = result.stdout.splitlines()
    if actual != want:
        index = next((i for i, (a, b) in enumerate(zip(actual, want)) if a != b),
                     min(len(actual), len(want)))
        row = index - index // (CHUNK + 1)
        raise ValueError(f"observation {row}: {rows[row:row+1]!r}, "
                         f"observed {actual[index:index+1]!r}, expected {want[index:index+1]!r}")
    rejected = sum(expected == INVALID for _, _, _, expected in rows)
    return {"observations": len(rows), "exact": len(rows) - rejected, "rejected": rejected,
            "typed_scalar_observations": sum(kind.startswith("typed_") for kind, *_ in rows)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler", required=True, type=Path)
    opt = parser.parse_args()
    state = {"schema": 1, "seed": SEED, "stable_release_verified": False}
    try:
        with tempfile.TemporaryDirectory(prefix="dur215-unicode-oracle-") as directory:
            result = verify(opt.compiler.resolve(strict=True), Path(directory))
    except (OSError, ValueError, subprocess.SubprocessError) as err:
        print(json.dumps({**state, "passed": False, "error": str(err)}, sort_keys=True))
        return 2
    print(json.dumps({**state, "passed": True, **result}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
