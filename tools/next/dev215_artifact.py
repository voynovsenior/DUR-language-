#!/usr/bin/env python3
"""Bind a locally verified development ZIP to its exact Actions run."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys

VARIANTS = ("macOS-arm64", "macOS-x64", "Windows-x64", "Linux-x64")
REPO = "voynovsenior/DUR-language-"
REF = "refs/heads/dev/dur-2.1.5-readiness"


def describe(root, variant, commit, run, attempt):
    if variant not in VARIANTS or not re.fullmatch(r"[a-f0-9]{40}", commit):
        raise ValueError("invalid dev package variant or commit")
    if type(run) is not int or type(attempt) is not int or min(run, attempt) < 1:
        raise ValueError("invalid Actions run or attempt")
    actual = subprocess.check_output(
        ["git", "-C", str(root), "rev-parse", "--verify", "HEAD"], text=True
    ).strip()
    if actual != commit:
        raise ValueError("packaged checkout does not match the requested commit")
    directory = root / "dist-next"
    if not directory.is_dir() or directory.is_symlink():
        raise ValueError("missing development archive directory")
    name = f"DUR-Next-2.1.5-dev-{variant}.zip"
    archive = directory / name
    checksum = directory / (name + ".sha256")
    for path in (archive, checksum):
        if not path.is_file() or path.is_symlink():
            raise ValueError(f"missing regular file: {path.name}")
    digest = hashlib.sha256()
    with archive.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    sha = digest.hexdigest()
    if checksum.read_bytes() != f"{sha}  {name}\n".encode("ascii"):
        raise ValueError("published sidecar does not match the development archive")
    output = directory / (name + ".json")
    payload = {
        "schema": "dur-2.1.5-dev-package/1",
        "repository": REPO, "ref": REF, "commit": commit,
        "run_id": run, "run_attempt": attempt, "variant": variant,
        "version": "2.1.5-dev", "archive": name, "sha256": sha,
        "stable": False, "publish_allowed": False,
    }
    # Exclusive creation also rejects an existing symlink.
    with output.open("x", encoding="ascii", newline="\n") as out:
        out.write(json.dumps(payload, sort_keys=True) + "\n")
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--variant", choices=VARIANTS, required=True)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--run", type=int, required=True)
    parser.add_argument("--attempt", type=int, required=True)
    ns = parser.parse_args()
    try:
        path = describe(Path(__file__).resolve().parents[2], ns.variant, ns.commit, ns.run, ns.attempt)
    except (OSError, ValueError, subprocess.SubprocessError) as err:
        print(f"development artifact: {err}", file=sys.stderr)
        return 2
    print(path.name)
    return 0


if __name__ == "__main__":
    sys.exit(main())
