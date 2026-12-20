#!/usr/bin/env python3
"""Check a downloaded DUR 2.1.5-dev Actions wrapper without extracting or executing it."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sys
import zipfile
import zlib

VARIANTS = ("macOS-arm64", "macOS-x64", "Windows-x64", "Linux-x64")
LIMIT = 128 * 1024 * 1024


def check(path, variant, commit, run, attempt, outer_sha):
    if (variant not in VARIANTS or not re.fullmatch(r"[a-f0-9]{40}", commit)
            or not re.fullmatch(r"[a-f0-9]{64}", outer_sha)
            or type(run) is not int or type(attempt) is not int or min(run, attempt) < 1):
        raise ValueError("invalid expected GitHub identity or digest")
    name = f"DUR-Next-2.1.5-dev-{variant}.zip"
    with path.open("rb") as source:
        h = hashlib.sha256()
        size = 0
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            size += len(chunk)
            if size > LIMIT:
                raise ValueError("Actions wrapper exceeds size limit")
            h.update(chunk)
        if h.hexdigest() != outer_sha:
            raise ValueError("Actions wrapper differs from the supplied GitHub digest")
        source.seek(0)
        with zipfile.ZipFile(source) as wrapper:
            members = wrapper.infolist()
            if sorted(x.filename for x in members) != sorted([name, name + ".json", name + ".sha256"]):
                raise ValueError("unexpected, duplicate or missing member")
            for member in members:
                if member.file_size > (LIMIT if member.filename == name else 4096):
                    raise ValueError("member exceeds verification limit")
            digest = hashlib.sha256()
            with wrapper.open(name) as binary:
                for chunk in iter(lambda: binary.read(1024 * 1024), b""):
                    digest.update(chunk)
            inner = digest.hexdigest()
            if wrapper.read(name + ".sha256") != f"{inner}  {name}\n".encode("ascii"):
                raise ValueError("inner package digest does not match checksum file")
            receipt = {
                "schema": "dur-2.1.5-dev-package/1", "repository": "voynovsenior/DUR-language-",
                "ref": "refs/heads/dev/dur-2.1.5-readiness", "commit": commit,
                "run_id": run, "run_attempt": attempt, "variant": variant,
                "version": "2.1.5-dev", "archive": name, "sha256": inner,
                "stable": False, "publish_allowed": False,
            }
            if wrapper.read(name + ".json") != (json.dumps(receipt, sort_keys=True) + "\n").encode("ascii"):
                raise ValueError("receipt does not match the requested development build")
    return inner


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("zip", type=Path)
    parser.add_argument("--variant", choices=VARIANTS, required=True)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--run", type=int, required=True)
    parser.add_argument("--attempt", type=int, required=True)
    parser.add_argument("--outer-sha256", required=True, help="GitHub Actions artifact digest (bare hex)")
    args = parser.parse_args()
    try:
        inner = check(args.zip, args.variant, args.commit, args.run, args.attempt, args.outer_sha256)
    except (OSError, ValueError, RuntimeError, EOFError, zipfile.BadZipFile, zlib.error) as error:
        print(f"development download rejected: {error}", file=sys.stderr)
        return 2
    print(f"verified development package (not stable): {args.variant} {inner}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
