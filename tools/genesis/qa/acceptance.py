#!/usr/bin/env python3
"""Independent public-CLI acceptance probe for Genesis scalar v1; uses only temp files."""
import argparse
import base64
import collections
import json
import pathlib
import subprocess
import sys
import tempfile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("genesis", type=pathlib.Path)
    parser.add_argument("--cc", default="cc")
    parser.add_argument("--rustc", default="rustc")
    args = parser.parse_args()
    cli = str(args.genesis.resolve(strict=True))
    counts = collections.Counter()
    sentinel = pathlib.Path(__file__).resolve().parents[1] / "sentinel"

    def run(argv, rc=0):
        p = subprocess.run(argv, cwd=wd, capture_output=True, timeout=30)
        if p.returncode != rc:
            raise RuntimeError(f"{argv}: want exit {rc}, got {p.returncode}: {p.stderr.decode(errors='replace')}")
        return p

    def check(v, category, desc):
        if not v:
            raise ValueError(f"{category}: {desc}")
        counts[category] += 1

    with tempfile.TemporaryDirectory() as td:
        wd = pathlib.Path(td)
        module = wd / "session.dur"
        module.write_text("// пример\nint main() { return (5 - 8) * (2 - 9); }\n")
        wire = wd / "session.durir"
        run([cli, "ir", module, "--out", wire])
        source = module.read_bytes()
        wirebytes = wire.read_bytes()
        start = source.index(b"(5")
        stop = source.index(b";")
        check(wirebytes == (f"DURIR 1 i64-checked\nfn main {start} {stop}\nconst 5\nconst 8\nsub\nconst 2\nconst 9\nsub\nmul\nend\n").encode(),
              "wire", "postfix ordering or UTF-8 byte mapping")
        check(run([cli, "ir", wire]).stdout == wirebytes, "wire", "canonical re-encode")
        for lang, suffix in (("c", "c"), ("rust", "rs")):
            candidate = wd / ("sample." + suffix)
            run([cli, "convert", wire, "--to", lang, "--out", candidate])
            check(run([cli, "convert", module, "--to", lang]).stdout == candidate.read_bytes(),
                  "wire", f"source vs IR {lang}")
            for opt in (0, 2):
                exe = wd / "runner"
                cmd = ([args.cc, "-std=c11", f"-O{opt}"] if lang == "c" else [args.rustc, "-C", f"opt-level={opt}"])
                run([*cmd, candidate, "-o", exe])
                check(run([exe]).stdout == b"21\n", "native", f"{lang} O{opt}")
        for label in ("arm64-macos", "arm64-linux", "x86_64-linux"):
            a = run([cli, "llvm", module, "--target", label]).stdout
            b = run([cli, "llvm", wire, "--target", label]).stdout
            check(a == b and b"define i32 @dur3_main" in a, "llvm_emit", label)
        # Native C/Rust must trap on the intermediate +1, not produce MAX.
        edge = wd / "edge.durir"
        edge.write_text("DURIR 1 i64-checked\nfn main 0 1\nconst 9223372036854775807\nconst 1\nadd\nconst 1\nsub\nend\n")
        for lang, suffix in (("c", "c"), ("rust", "rs")):
            fp = wd / ("trap." + suffix)
            run([cli, "convert", edge, "--to", lang, "--out", fp])
            exe = wd / "trap"
            run(([args.cc, "-O2"] if lang == "c" else [args.rustc, "-O"]) + [fp, "-o", exe])
            p = run([exe], 1)
            check(not p.stdout and b"overflow" in p.stderr, "native", f"intermediate overflow {lang}")
        # A previously created user file is never overwritten, even for a rejected input.
        prev = wd / "keep.c"
        prev.write_bytes(b"keep me")
        for command in ([cli, "convert", wire, "--to", "c", "--out", prev],
                        [cli, "ir", module, "--out", prev]):
            p = subprocess.run(command, cwd=wd, capture_output=True, timeout=30)
            check(p.returncode != 0 and prev.read_bytes() == b"keep me", "refusal", "output exists")
        new = wd / "unwanted"
        for a in ([cli, "convert", module, "--to", "swift"], [cli, "llvm", module, "--target", "unmatched"]):
            p = subprocess.run([*a, "--out", new], cwd=wd, capture_output=True, timeout=30)
            check(p.returncode != 0 and not p.stdout and not new.exists(), "refusal", str(a))
        for bad in [wirebytes.replace(b" 5\n", b" +5\n"), wirebytes+b"\n", wirebytes.replace(b"sub\n", b"add!\n"),
                    wirebytes.replace(b"const 5", b"arg 0"), wirebytes.replace(b"const 8\n", b""),
                    wirebytes.replace(b"const 5", b"const 9223372036854775808"), b"DURIR 1 i64-checked\n"*16000]:
            wire.write_bytes(bad)
            p = subprocess.run([cli, "convert", wire, "--to", "c", "--out", new], cwd=wd, capture_output=True, timeout=30)
            check(p.returncode != 0 and not p.stdout and not new.exists(), "refusal", "invalid IR")
        for decl in ["int dead(int x){ return x << 2; }", "int dead(int x){ return x >> 1; }",
                     "int dead(int x){ return main(); }"]:
            module.write_text("int main(){return 1;}\n" + decl)
            p = subprocess.run([cli, "ir", module, "--out", new], cwd=wd, capture_output=True, timeout=30)
            check(p.returncode != 0 and not new.exists(), "refusal", "unsupported unused decl")

        # Parse a real projection, then compare against the prebuilt leaf in the independent
        # validator's public test object. Change the literal (valid IR but different behavior).
        module.write_text("int answer(){return 42;}\nint main(){return 0;}\n")
        wire.write_bytes(run([cli,"ir",module]).stdout)
        obj = wd / "leaf.o"
        obj.write_bytes(base64.b64decode((sentinel / "fixtures/llvm19-macos-arm64.o.b64").read_bytes()))
        cmd = [sys.executable, sentinel / "sentinel.py", wire, obj, "answer", "--source", module]
        rep = json.loads(run(cmd).stdout)
        check(rep["status"] == "VERIFIED_LEAF", "sentinel", "baseline leaf")
        wire.write_bytes(wire.read_bytes().replace(b"const 42",b"const 41"))
        check(json.loads(run(cmd, 2).stdout)["status"] == "UNVERIFIED", "sentinel", "changed expectation")
        wire.write_bytes(run([cli,"ir",module]).stdout)
        changed = bytearray(obj.read_bytes())
        pos = rep["object_offset"]
        changed[pos:pos+4] = bytes.fromhex("c0035fd6")  # Ordinary RET instead of leaf body
        obj.write_bytes(changed)
        check(json.loads(run(cmd, 2).stdout)["status"] == "UNVERIFIED", "sentinel", "changed return")
    print(json.dumps({"result":"passed","checks":dict(counts), "total":sum(counts.values()),
                      "not_covered":["native macOS execution","whole-program equivalence"]},sort_keys=True))


if __name__ == "__main__":
    main()
