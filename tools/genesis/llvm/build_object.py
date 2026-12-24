#!/usr/bin/env python3
"""Build a Genesis .dur or checked .durir file into a relocatable object, without linking/running it."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

TARGET = {"arm64-macos": "arm64-apple-macosx11.0.0", "arm64-linux": "aarch64-unknown-linux-gnu",
          "x86_64-linux": "x86_64-unknown-linux-gnu"}


def executable(name, llvm_bin=None):
    if llvm_bin is not None:
        path = (llvm_bin / name).resolve()
    else:
        path = shutil.which(name)
    if not path or not os.access(path, os.X_OK):
        raise ValueError(f"{name} not found; supply --llvm-bin for opt and llc")
    return str(path)


def build(dur, src, target, out, llvm_bin=None):
    # Source, tool installation, and destination directory must be trusted by caller.
    src, out = Path(src).resolve(strict=True), Path(out).absolute()
    if src.suffix not in (".dur", ".durir"):
        raise ValueError("input must be a .dur or .durir file")
    if os.path.lexists(out):
        raise FileExistsError(f"refusing to overwrite {out}")
    opt, llc = (executable(k, llvm_bin) for k in ("opt", "llc"))
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        ir, obj = Path(tmp) / "checked.ll", Path(tmp) / "module.o"
        subprocess.run([dur, "llvm", str(src), "--target", target, "--out", str(ir)], check=True)
        subprocess.run([opt, "-passes=verify", "-disable-output", str(ir)], check=True)
        subprocess.run([llc, "-O2", "-filetype=obj", "-relocation-model=pic",
                        "-mtriple=" + TARGET[target], str(ir), "-o", str(obj)], check=True)
        # Exclusive publication, even if another process created the destination after our check.
        os.link(obj, out)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--target", choices=TARGET, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--dur", default="dur-genesis")
    parser.add_argument("--llvm-bin", type=Path, help="directory with opt and llc, LLVM 19 tested")
    args = parser.parse_args()
    try:
        build(args.dur, args.source, args.target, args.out, args.llvm_bin)
    except (OSError, ValueError, subprocess.SubprocessError) as err:
        print("Turbo:", err, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
