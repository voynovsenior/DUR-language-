#!/usr/bin/env python3
"""Exercise real compiler resource boundaries without a compiler toolchain on PATH."""
import argparse
from dataclasses import dataclass
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time


@dataclass(frozen=True)
class TypedFailure:
    message: str


def cases():
    limits = [(65_536, None), (65_537, "source byte limit")]
    for count, diagnostic in limits:
        prefix = b"int main(){return 42;}\n//"
        yield f"bytes-{count}", {"main.dur": prefix.ljust(count, b" ")}, diagnostic
    for extra in (False, True):
        # The entry shell and declarations contribute 20 tokens.
        source = ("int main(){mut int x=0;" + ("mut " if extra else "")
                  + "int y=0;" + "x=x;" * 2495 + "return x;}").encode()
        yield f"tokens-{10_000 + int(extra)}", {"main.dur": source}, "token limit" if extra else None
    for count, diagnostic in [(65_536, None), (65_537, "source byte limit")]:
        prefix = b"int main(){return 42;}\n/*"
        unit = "π🙂".encode()
        units, remainder = divmod(count - len(prefix) - 2, len(unit))
        source = prefix + unit * units + b" " * remainder + b"*/"
        assert len(source) == count and len(source.decode("utf-8")) < 65_536
        yield f"utf8-comment-bytes-{count}", {"main.dur": source}, diagnostic
    for extra in (False, True):
        # The comment contains syntax-like bytes and a multibyte scalar,
        # but none count as tokens. The final '}' is token 10,001 when
        # the additional 'mut' is present.
        source = ("int main(){mut int x=0;" + ("mut " if extra else "")
                  + "int y=0;" + "/* {π} */x=x;" * 2495 + "return x;}").encode()
        failure = ("token limit", len(source) - 1) if extra else None
        yield f"tokens-amid-comment-trivia-{10_000 + int(extra)}", {"main.dur": source}, failure
    for count, failure in [(128, None), (129, "import limit")]:
        one = "import/**/existing;/* π */".encode()
        data = one * count + b"int main(){return 42;}"
        diagnostic = None if failure is None else (failure, len(one) * (count - 1))
        yield f"imports-amid-comment-trivia-{count}", {
            "main.dur": data, "existing.dur": b"",
        }, diagnostic
    for count, diagnostic in [(63, None), (64, "block nesting limit")]:
        source = ("int main(){" + "{" * count + "}" * count + "return 42;}").encode()
        yield f"blocks-{count}", {"main.dur": source}, diagnostic
    for count, diagnostic in [(16, None), (17, "import depth limit")]:
        files = {"main.dur": b"import p1; int main(){return 42;}"}
        for index in range(1, count):
            nested = "" if index + 1 == count else f"import p{index + 1};"
            files[f"p{index}.dur"] = f"module p{index}; {nested} int f{index}(){{return {index};}}".encode()
        yield f"imports-{count}", files, diagnostic
    for count in (63, 64):
        source = ("/* π */ int main(){return 1" + "+1" * count + ";}").encode()
        diagnostic = None if count == 63 else ("expression tree depth limit", source.rindex(b"+"))
        yield f"expression-height-{count + 1}", {"main.dur": source}, diagnostic
    for count in (63, 64):
        # Grouping consumes parser recursion without increasing tree height.
        prefix = ("/* π */ int main(){return " + "(" * count).encode()
        source = prefix + b"1" + b")" * count + b";}"
        diagnostic = None if count == 63 else ("expression nesting limit", len(prefix))
        yield f"parser-expression-nesting-{count}", {"main.dur": source}, diagnostic
    balanced = "1"
    for _ in range(9):
        balanced = f"({balanced}+{balanced})"
    yield "balanced-expression-1023-nodes", {
        "main.dur": f"int main(){{return {balanced};}}".encode(),
    }, None
    for count, diagnostic in [(64, None), (65, "project file limit")]:
        sources = {f"m{index}.dur": b"" for index in range(1, count)}
        header = "".join(f"import m{index};" for index in range(1, count))
        sources["main.dur"] = (header + "int main(){return 42;}").encode()
        yield f"project-files-{count}", sources, diagnostic
    for count, diagnostic in [(128, None), (129, "import limit")]:
        header = "import existing;" * count
        source = (header + "int main(){return 42;}").encode()
        yield f"direct-import-declarations-{count}", {
            "main.dur": source, "existing.dur": b"",
        }, diagnostic
    for extra, diagnostic in [(0, None), (1, "source byte limit")]:
        count = 1_048_576 + extra
        header = "".join(f"import large{index};" for index in range(1, 17))
        source = (header + "int main(){return 42;}\n//").encode()
        sources = {"main.dur": source.ljust(65_536 - 1 + extra, b" ")}
        for index in range(1, 16):
            sources[f"large{index}.dur"] = b"//".ljust(65_536, b" ")
        sources["large16.dur"] = b" "
        assert sum(map(len, sources.values())) == count
        yield f"project-bytes-{count}", sources, diagnostic
    # Independently vary one declaration dimension at a time. Every
    # source below stays well under the byte, token and expression caps.
    prefix = "/* π 🦀 */ "
    entry = "int main(){return 42;}"
    for count in (32, 33):
        declaration = "struct Record {" + "".join(f"int f{i};" for i in range(count)) + "}"
        source = (prefix + declaration + entry).encode()
        diagnostic = None if count == 32 else TypedFailure("structure Record exceeds 32 fields")
        yield f"record-field-count-{count}", {"main.dur": source}, diagnostic
        variants = "enum Tag {" + ",".join(f"V{i}" for i in range(count)) + "}"
        source = (prefix + variants + entry).encode()
        diagnostic = None if count == 32 else ("too many enum variants (max 32)", source.index(b"V32"))
        yield f"enum-variant-count-{count}", {"main.dur": source}, diagnostic
    for extra in (False, True):
        size = 256 + int(extra)
        fields = "Grain a;Grain b;Grain c;Grain d;" + ("bool extra;" if extra else "")
        source = (prefix + "struct Grain {int[64] data;} struct Record {" + fields + "}" + entry).encode()
        diagnostic = TypedFailure("structure Record exceeds 256 transitive scalar cells") if extra else None
        yield f"record-transitive-cell-count-{size}", {"main.dur": source}, diagnostic
    # Sorted record names drive the layout walk. Vary their dependency
    # direction to exercise both fresh traversal and cached child depths.
    for levels in (8, 9):
        for direction in ("fresh", "cached"):
            names = [f"R{i}" for i in range(levels)]
            if direction == "cached":
                names.reverse()
            declarations = "".join(f"struct {owner} {{{child} field;}}"
                                   for owner, child in zip(names, names[1:] + ["int"]))
            failure = None if levels == 8 else TypedFailure("exceeds 8 record levels")
            yield f"record-depth-{direction}-{levels}", {
                "main.dur": (prefix + declarations + entry).encode(),
            }, failure
    for count in (8, 9):
        types = ["int"] * min(count, 8) + (["bool"] if count == 9 else [])
        source = (prefix + "enum Packet {Data(" + ",".join(types) + ")}" + entry).encode()
        diagnostic = None if count == 8 else ("too many enum payload types (max 8)", source.index(b"bool"))
        yield f"enum-payload-count-{count}", {"main.dur": source}, diagnostic
        items = ["1"] * min(count, 8) + (["2"] if count == 9 else [])
        source = (prefix + "int main(){auto value=(" + ",".join(items) + ");return value.0;}").encode()
        diagnostic = None if count == 8 else ("tuple literal exceeds 8 items", source.index(b"2"))
        yield f"tuple-literal-item-count-{count}", {"main.dur": source}, diagnostic

    # Independent lower/upper edges: the annotation stays valid in all
    # literal probes, so it cannot hide a literal-parser regression.
    for n in (0, 1, 64, 65):
        source = (prefix + f"struct Row {{int[{n}] cells;}}" + entry).encode()
        where = source.index(str(n).encode(), source.index(b"["))
        failure = None if 1 <= n <= 64 else ("array length must be a decimal integer in 1..=64", where)
        yield f"array-type-length-{n}", {"main.dur": source}, failure
        items = ",".join(["1"] * min(n, 64) + (["2"] if n == 65 else []))
        width = min(max(n, 1), 64)
        source = (prefix + f"int main(){{int[{width}] v=[{items}];return v[0];}}").encode()
        failure = None
        if n == 0:
            failure = ("array literal cannot be empty", source.index(b"=[") + 1)
        elif n == 65:
            failure = ("array literal length exceeds 64", source.index(b",2") + 1)
        yield f"array-literal-length-{n}", {"main.dur": source}, failure


def run(compiler, workspace):
    empty = workspace / "no-toolchain"
    empty.mkdir()
    env = {**os.environ, "PATH": str(empty), "LC_ALL": "C", "TZ": "UTC", "CARGO_NET_OFFLINE": "true"}
    for key in ("DUR_STORAGE_ROOT", "DUR_NET_ADDR", "GH_TOKEN", "GITHUB_TOKEN"):
        env.pop(key, None)
    observations = []
    for name, sources, diagnostic in cases():
        folder = workspace / name
        folder.mkdir()
        for path, data in sources.items():
            (folder / path).write_bytes(data)
        start = time.monotonic_ns()
        with tempfile.TemporaryFile() as output, tempfile.TemporaryFile() as error:
            ret = subprocess.run([compiler, "check-json", "main.dur"], cwd=folder, env=env,
                                 stdin=subprocess.DEVNULL, stdout=output, stderr=error, timeout=10)
            count = (time.monotonic_ns() - start) // 1_000
            error.seek(0)
            output.seek(0)
            raw = output.read(65_537)
            if error.read(1) or len(raw) > 65_536:
                raise ValueError(f"{name}: invalid compiler output")
        actual = json.loads(raw)
        stage = "load"
        primary_start = None
        if isinstance(diagnostic, TypedFailure):
            stage, diagnostic = "type", diagnostic.message
        elif isinstance(diagnostic, tuple):
            diagnostic, primary_start = diagnostic
        if diagnostic is None:
            if ret.returncode != 0 or actual != {"ok": True, "diagnostic": None}:
                raise ValueError(f"{name}: accepted boundary did not pass: {actual!r}")
        elif (ret.returncode != 1 or actual.get("ok") is not False
              or actual["diagnostic"]["stage"] != stage
              or actual["diagnostic"]["code"] != "DUR-E-" + stage.upper()
              or diagnostic not in actual["diagnostic"]["message"]):
            raise ValueError(f"{name}: wrong boundary diagnostic: {actual!r}")
        elif primary_start is not None:
            primary = {"file": "main.dur", "start": primary_start, "end": primary_start + 1}
            if actual["diagnostic"].get("primary") != primary:
                raise ValueError(f"{name}: wrong boundary byte range: {actual!r}")
        observations.append({"case": name, "accepted": diagnostic is None, "wall_us": count})
    return observations


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler", required=True, type=Path)
    opts = parser.parse_args()
    state = {"schema": 1, "stable_release_verified": False}
    try:
        with tempfile.TemporaryDirectory(prefix="dur215-resource-") as directory:
            result = run(opts.compiler.resolve(strict=True), Path(directory))
    except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError) as err:
        print(json.dumps({**state, "passed": False, "error": str(err)}, sort_keys=True))
        return 2
    telemetry = {}
    if os.name == "posix" and sys.platform == "linux":
        import resource

        usage = resource.getrusage(resource.RUSAGE_CHILDREN)
        telemetry = {
            "peak_child_rss_kib": usage.ru_maxrss,
            "total_child_cpu_us": round((usage.ru_utime + usage.ru_stime) * 1_000_000),
        }
    print(json.dumps({**state, "passed": True, "witnesses": result, "telemetry": telemetry}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
