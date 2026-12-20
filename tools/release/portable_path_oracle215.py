#!/usr/bin/env python3
"""Compare bounded DUR path operations with independent textual rules."""
import argparse
import json
import os
from pathlib import Path
import random
import re
import subprocess
import tempfile


SEED = 2150206
CHUNK = 36
NONE = "!none"
DEVICE = re.compile(r"(?:con|nul|prn|aux|(?:com|lpt)[0-9])(?:\.|$)")
COMPONENT = re.compile(r"[a-z0-9](?:[a-z0-9._-]{0,62}[a-z0-9])?")
RENDER = """
void write_optional(Option<string> result){
    match(result){
        Option::Some(text)=>{int written=print_text(text);},
        Option::None=>{int written=print_text("!none");}
    }
}
void observe(string value,string suffix){
    if(portable_path_valid(value)){int written=print_text("yes");}
    else{int written=print_text("no");}
    write_optional(try_portable_path_parent(value));
    write_optional(try_portable_path_leaf(value));
    write_optional(try_portable_path_join(value,suffix));
}
"""


def valid(text):
    if not text or len(text.encode("utf-8")) > 256 or text.count("/") > 7:
        return False
    return all(COMPONENT.fullmatch(component) and ".." not in component
               and not DEVICE.match(component) for component in text.split("/"))


def observations():
    rng = random.Random(SEED)
    parts = ["a", "1", "logs", "run-02", "file.log", "c0m1", "auxv", "set_5",
             "", ".", "..", "aux.txt", "con", "com0", "lpt9", "UPPER", "é",
             "a..b", "x.", "_r", "x:", "a b", "a\\b", "a" * 64, "a" * 65]
    rows = [(piece, "out") for piece in parts]
    rows.extend([("a/b/c/d/e/f/g/h", "z"),
                 ("/".join(["a" * 64] * 3 + ["b" * 61]), "x"),
                 ("out/in", "tail/part"),
                 ("a//b", "good"),
                 ("/bin/sh", "good"),
                 ("c:/file", "good")])
    for _ in range(220):
        path = "/".join(rng.choices(parts, k=rng.randrange(1, 10)))
        suffix = "/".join(rng.choices(parts, k=rng.randrange(1, 4)))
        rows.append((path, suffix))
    for _ in range(100):
        def part():
            return f"p{rng.randrange(100_000)}-{rng.randrange(1_000)}.dat"
        rows.append(("/".join(part() for _ in range(rng.randrange(1, 5))),
                     "/".join(part() for _ in range(rng.randrange(1, 4)))))
    checks = []
    for path, suffix in rows:
        accepted = valid(path)
        fields = path.split("/")
        parent = "/".join(fields[:-1]) if accepted and len(fields) > 1 else NONE
        leaf = fields[-1] if accepted else NONE
        joined = path + "/" + suffix
        exact = joined if accepted and valid(suffix) and valid(joined) else NONE
        checks.append((path, suffix, ["yes" if accepted else "no", parent, leaf, exact]))
    return checks


def verify(compiler, cwd):
    rows = observations()
    parts, expected = [], []
    for i in range(0, len(rows), CHUNK):
        batch = rows[i:i + CHUNK]
        script = cwd / f"paths{len(parts)}.dur"
        calls = "\n".join(f"    observe({json.dumps(p, ensure_ascii=False)},"
                          f"{json.dumps(s, ensure_ascii=False)});" for p, s, _ in batch)
        script.write_text(RENDER + "int main(){\n" + calls + "\n    return 0;\n}\n", encoding="utf-8")
        parts.append(script)
        expected.extend(line for _, _, lines in batch for line in lines)
        expected.append("0")
    out = subprocess.run([compiler, "run-batch", "--profile", "speed", *parts],
                         cwd=cwd, env={**os.environ, "CARGO_NET_OFFLINE": "true"},
                         stdin=subprocess.DEVNULL, capture_output=True, encoding="utf-8",
                         check=False, timeout=360)
    if out.returncode or out.stderr:
        raise ValueError(f"native path run failed: {out.stderr[-1600:]}")
    actual = out.stdout.splitlines()
    if actual != expected:
        first = next((i for i, (a, b) in enumerate(zip(actual, expected)) if a != b),
                     min(len(actual), len(expected)))
        index = (first - first // (4 * CHUNK + 1)) // 4
        raise ValueError(f"row {index}: {rows[index:index+1]!r}; "
                         f"expected {expected[first:first+1]!r}, got {actual[first:first+1]!r}")
    return {"inputs": len(rows), "observations": 4 * len(rows),
            "valid_input": sum(lines[0] == "yes" for _, _, lines in rows),
            "valid_joins": sum(lines[3] != NONE for _, _, lines in rows)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler", required=True, type=Path)
    opt = parser.parse_args()
    state = {"schema": 1, "seed": SEED, "stable_release_verified": False}
    try:
        with tempfile.TemporaryDirectory(prefix="dur215-path-oracle-") as directory:
            result = verify(opt.compiler.resolve(strict=True), Path(directory))
    except (OSError, ValueError, subprocess.SubprocessError) as err:
        print(json.dumps({**state, "passed": False, "error": str(err)}, sort_keys=True))
        return 2
    print(json.dumps({**state, "passed": True, **result}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
