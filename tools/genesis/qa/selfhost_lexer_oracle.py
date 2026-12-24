#!/usr/bin/env python3
"""Build the genuine DUR lexer and compare dynamic byte fixtures to a regex oracle."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import random
import re
import subprocess
import tempfile

KEYWORDS = set(b"int bool true false if else return pure mut while".split())
ASCII_WHITE = b" \t\r\n\v\f"
TOKEN = re.compile(rb"(?P<name>[A-Za-z_][A-Za-z_0-9]*)|(?P<decimal>[0-9]+)|"
                   rb"(?P<compound>==|!=|<=|>=|&&|\|\||<<|>>)|"
                   rb"(?P<symbol>[()\[\]{}.,:;+*/%=!<>&|^~\-])")
WHITE = re.compile(rb"[ \t\r\n\v\f]+")
LINE = re.compile(rb"//[^\n]*")
BLOCK = re.compile(rb"/\*.*?\*/", re.DOTALL)

def oracle(data):
    if len(data) > 4096:
        return "ERR source_limit 0"
    for i, b in enumerate(data):
        if b not in ASCII_WHITE and not 32 <= b <= 126:
            return f"ERR invalid_byte {i}"
    at = 0
    tokens = []
    while at < len(data):
        if m := WHITE.match(data, at):
            at = m.end()
            continue
        if data.startswith(b"//", at):
            at = LINE.match(data, at).end()
            continue
        if data.startswith(b"/*", at):
            m = BLOCK.match(data, at)
            if not m:
                return f"ERR unterminated_comment {at}"
            at = m.end()
            continue
        m = TOKEN.match(data, at)
        if not m:
            return f"ERR unsupported_character {at}"
        tag = m.lastgroup
        end = m.end()
        if tag == "name" and m.group() in KEYWORDS:
            tag = "keyword"
        if tag == "decimal" and re.match(rb"[a-zA-Z_]",data[end:end+1]):
            return f"ERR numeric_suffix {end}"
        if len(tokens) == 96:
            return f"ERR token_limit {at}"
        tokens.append(f"{tag} {at} {end}")
        at = end
    return "\n".join(["OK", *tokens, f"eof {len(data)} {len(data)}"])

def main():
    if not __debug__:
        raise SystemExit("Oracle checks require assertions: unset PYTHONOPTIMIZE and run without -O.")
    parser = argparse.ArgumentParser()
    parser.add_argument("compiler", type=Path)
    parser.add_argument("--source", type=Path, default=Path(__file__).resolve().parents[3] / "examples/genesis/selfhost/lexer.dur")
    parser.add_argument("--existing-binary", type=Path, help="Reuse an explicitly supplied already built lexer for comparison")
    parser.add_argument("--boundary-sweep", action="store_true", help="Add exhaustive ASCII-byte and token-cap boundary fixtures")
    args = parser.parse_args()
    compiler = args.compiler.resolve()
    source = args.source.resolve()
    env = os.environ.copy()
    for key in ["DUR_STORAGE_ROOT","DUR_NET_ADDR"]:
        env.pop(key,None)
    with tempfile.TemporaryDirectory(prefix="dur-lexer-oracle-") as td:
        root = Path(td)
        binary = args.existing_binary.resolve() if args.existing_binary else root / ("lexer.exe" if os.name == "nt" else "lexer")
        if not args.existing_binary:
            subprocess.run([compiler,"check",source],check=True,env=env,timeout=60)
            subprocess.run([compiler,"build",source,binary],check=True,env=env,timeout=240)
        store = root / "store"
        store.mkdir()
        path = store / "source.dur"
        denied = subprocess.run([binary],capture_output=True,env=env,timeout=10)
        assert denied.returncode == 0 and denied.stdout == b"-1\n" and not denied.stderr, denied
        fixture_env = dict(env,DUR_STORAGE_ROOT=str(store))
        missing = subprocess.run([binary],capture_output=True,env=fixture_env,timeout=10)
        assert missing.returncode == 0 and missing.stdout == b"-2\n" and not missing.stderr, missing
        cases = [
            b"", b" \t\r\n\v\f", b"int main(){return 42;}",
            b"bool x = true; if(x != false && 7<=9) {return 1;}",
            b"_foo9 returnValue 0 007 ", b"/*a\ncomment*/int//line\nreturn",
            b"//comment only", b"/", b"/**/", b"/*unterminated", b"x /* *",
            b"()[]{}.,:;+*/%=!<>&|^~- == != <= >= && || << >>",
            b"123abc", b"12_3", b"\x00", b"x\xff", "имя".encode(), b"//\x7f",
            b"'c'", b'"x"', b"@!", b"1e2", b"0x10", b" 1.2",
            b"a"*4096, b" "*4096, b"a"*4097,
            b"+"*96, b"+"*97, b"z "*96, b"z "*97, b"/*"+b" "*4092+b"*/",
            b"1"*4096, b"_"*4096, b"*/", b"/* /* */x",
        ]
        rng = random.Random(37)
        pieces = [b"int",b"name_42",b"_",b"123",b"000",b"if",b"else",b"0abc",
                  b"//comment\n",b"/*comment*/",b"/*",b"=",b"==",b"&&",b"<=",b">>",b";",b"(",b")",
                  b"\xff",b"\x00",b"@",b"\t",b"\n",b" "]
        for _ in range(220):
            cases.append(b" ".join(rng.choices(pieces,k=rng.randrange(1,35))))
        for _ in range(220):
            cases.append(bytes(rng.choices(range(256),k=rng.randrange(0,128))))
        if args.boundary_sweep:
            # Exercise each byte at a nonzero offset, including inside comments.
            for b in range(256):
                cases.extend((b"x " + bytes([b]), b"/*" + bytes([b]) + b"*/"))
            for count in (95, 96, 97):
                for token in (b"return", b"identifier", b"007", b"&&"):
                    cases.append(b" ".join([token] * count))
        counts = {"OK":0,"ERR":0}
        for i,data in enumerate(cases):
            path.write_bytes(data)
            expected=oracle(data)
            actual=subprocess.run([binary],capture_output=True,env=fixture_env,timeout=15)
            assert actual.returncode==0 and not actual.stderr, (i,actual)
            assert actual.stdout==expected.encode("ascii")+b"\n0\n",(i,data[:120],expected[:300],actual.stdout[:300])
            assert path.read_bytes()==data
            counts[expected.split()[0]]+=1
        print(json.dumps({"profile":"dur-selfhost-lexer-oracle-v1","native_cases":len(cases),
                          "valid":counts["OK"],"rejected":counts["ERR"],"missing_authority_cases":2,
                          "source_sha256":hashlib.sha256(source.read_bytes()).hexdigest(),
                          "build_mode":"supplied-binary" if args.existing_binary else "fresh",
                          "compiler_sha256":None if args.existing_binary else hashlib.sha256(compiler.read_bytes()).hexdigest(),
                          "source_sha256_role":"reference-only" if args.existing_binary else "compiled-source",
                          "native_lexer_sha256":hashlib.sha256(binary.read_bytes()).hexdigest(),
                          "scope":"DUR-written ASCII lexical subset; Rust bootstrap and host; no parser/self-host compiler"},sort_keys=True))
if __name__=="__main__":
    main()
