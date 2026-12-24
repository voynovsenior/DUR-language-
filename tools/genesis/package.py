#!/usr/bin/env python3
"""Package a trusted, locally built dur-genesis native executable.

The commit is supplied by the builder, and binary provenance is not inferred
from its version string. Do not pass downloaded or otherwise untrusted code.
This produces an experimental preview, not a signed/notarized distribution.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import stat
import struct
import subprocess
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[2]
VERSION = "3.0.0-dev"
VERSION_STDOUT = b"DUR Genesis 3.0.0-dev (IR1/IR2/IR3/IR4/IR5/IR6/IR7 experimental)\n"
SCHEMA = "dur-genesis-package-v1"
PLATFORMS = ("macOS-arm64", "Linux-x64")
BINARY_PATH = "bin/dur-genesis"
MANIFEST_PATH = "MANIFEST.json"
PAYLOAD = (
    "LICENSE",
    "THIRD_PARTY_NOTICES.txt",
    "README.md",
    "docs/DUR-3.0-GENESIS-RU.md",
    "docs/GENESIS-QUICKSTART-RU.md",
    "examples/genesis/bitwise_demo.dur",
    "examples/genesis/shift_demo.dur",
    "examples/genesis/logical_demo.dur",
    "examples/genesis/bool_demo.dur",
    "examples/genesis/generic_demo.dur",
    "examples/genesis/typed_demo.dur",
    "examples/genesis/typed_lazy_demo.dur",
    "examples/genesis/typed_generic_demo.dur",
    "examples/genesis/typed_multi_generic_demo.dur",
    "examples/genesis/typed_nested_generic_demo.dur",
    "examples/genesis/typed_tuple_demo.dur",
    "examples/genesis/typed_nested_tuple_demo.dur",
    "examples/genesis/typed_record_demo.dur",
    "examples/genesis/typed_array_demo.dur",
    "examples/genesis/typed_mutation_demo.dur",
    "examples/genesis/typed_join_demo.dur",
    "examples/genesis/typed_range_demo.dur",
    "examples/genesis/typed_sequential_join_demo.dur",
    "examples/genesis/typed_enum_demo.dur",
    "examples/genesis/typed_chain_contract.dur",
    "examples/genesis/branch_demo.dur",
    "examples/genesis/calls_demo.dur",
    "examples/genesis/divrem_demo.dur",
    "examples/genesis/morph_demo.dur",
    "examples/genesis/nested_demo.dur",
    "examples/genesis/import/square.c",
    "examples/genesis/import/square.rs",
    "examples/genesis/import/mask.py",
    "examples/genesis/import/literal_shift.rs",
    "examples/genesis/import/literal_shift.py",
    "examples/genesis/import/typed_bool.c",
    "examples/genesis/import/typed_bool.rs",
    "examples/genesis/import/typed_bool.py",
    "examples/genesis/import/typed_bool.go",
    "examples/genesis/import/typed_i64.py",
    "examples/genesis/import/typed_i64.go",
    "examples/genesis/import/typed_i64.c",
    "examples/genesis/import/typed_i64.rs",
    "examples/genesis/import/typed_static_ops.go",
    "examples/genesis/import/typed_static_ops.rs",
    "examples/genesis/import/typed_local_witness.rs",
    "examples/genesis/import/typed_local_witness.go",
    "examples/genesis/import/typed_local_witness.c",
    "examples/genesis/import/typed_local_witness.py",
    "examples/genesis/import/typed_tuple_local.py",
    "examples/genesis/import/typed_rust_array.rs",
    "examples/genesis/import/typed_rust_mutation.rs",
    "examples/genesis/import/typed_go_mutation.go",
    "examples/genesis/import/typed_rust_joins.rs",
    "tools/genesis/time_machine.py",
    "tools/genesis/sentinel/sentinel.py",
    "tools/genesis/sentinel/verify_source.py",
    "tools/genesis/sentinel/verify_inventory.py",
    "tools/genesis/sentinel/verify_ir_equivalence.py",
    "tools/genesis/sentinel/proof-l4-neutral-identities.md",
    "tools/genesis/sentinel/proof-l4-checked-constants.md",
    "tools/genesis/sentinel/verify_typed_i64_locals.py",
    "tools/genesis/sentinel/verify_typed_i64_smt.py",
    "tools/genesis/sentinel/proof-l4-ir8-i64-qfbv-z3.md",
    "tools/genesis/sentinel/fixtures/typed-smt-before.dur",
    "tools/genesis/sentinel/fixtures/typed-smt-before.durir",
    "tools/genesis/sentinel/fixtures/typed-smt-equivalent.dur",
    "tools/genesis/sentinel/fixtures/typed-smt-equivalent.durir",
    "tools/genesis/sentinel/fixtures/typed-smt-mutant.dur",
    "tools/genesis/sentinel/fixtures/typed-smt-mutant.durir",
    "tools/genesis/sentinel/proof-l4-ir8-i64-linear-locals.md",
    "tools/genesis/sentinel/fixtures/typed-locals-before.dur",
    "tools/genesis/sentinel/fixtures/typed-locals-before.durir",
    "tools/genesis/sentinel/fixtures/typed-locals-after.dur",
    "tools/genesis/sentinel/fixtures/typed-locals-after.durir",
    "tools/genesis/sentinel/sentinel_typed_i64.py",
    "tools/genesis/sentinel/sentinel_typed_i64_elf.py",
    "tools/genesis/sentinel/sentinel_typed_i64_checked.py",
    "tools/genesis/sentinel/proof-l5-ir8-typed-i64-checked.md",
    "tools/genesis/sentinel/fixtures/typed-i64-checked.dur",
    "tools/genesis/sentinel/fixtures/typed-i64-checked.durir",
    "tools/genesis/sentinel/fixtures/typed-i64-checked.macho.b64",
    "tools/genesis/sentinel/fixtures/typed-i64-checked.elf.b64",
    "tools/genesis/sentinel/proof-l5-ir8-typed-i64-elf.md",
    "tools/genesis/sentinel/fixtures/typed-i64-leaves.elf.b64",
    "tools/genesis/sentinel/proof-l5-ir8-typed-i64.md",
    "tools/genesis/sentinel/fixtures/typed-i64-leaves.dur",
    "tools/genesis/sentinel/fixtures/typed-i64-leaves.durir",
    "tools/genesis/sentinel/fixtures/typed-i64-leaves.macho.b64",
    "tools/genesis/sentinel/verify_typed_boolean_equivalence.py",
    "tools/genesis/sentinel/proof-l4-ir8-bool.md",
    "tools/genesis/sentinel/README.md",
    "tools/genesis/sentinel/proof-divrem.md",
    "tools/genesis/sentinel/fixtures/divrem.dur",
    "tools/genesis/sentinel/fixtures/divrem.durir",
    "tools/genesis/sentinel/fixtures/divrem.macho.b64",
    "tools/genesis/sentinel/proof-bitwise.md",
    "tools/genesis/sentinel/fixtures/bitwise.dur",
    "tools/genesis/sentinel/fixtures/bitwise.durir",
    "tools/genesis/sentinel/fixtures/bitwise.macho.b64",
    "tools/genesis/sentinel/proof-shifts.md",
    "tools/genesis/sentinel/fixtures/shifts.dur",
    "tools/genesis/sentinel/fixtures/shifts.durir",
    "tools/genesis/sentinel/fixtures/shifts.macho.b64",
    "tools/genesis/sentinel/proof-bitwise-compose.md",
    "tools/genesis/sentinel/fixtures/bitwise-compose.dur",
    "tools/genesis/sentinel/fixtures/bitwise-compose.durir",
    "tools/genesis/sentinel/fixtures/bitwise-compose.macho.b64",
)
MAX_BINARY = 128 * 1024 * 1024
MAX_TEXT = 2 * 1024 * 1024


def digest(data):
    return hashlib.sha256(data).hexdigest()


def read_regular(path, limit):
    """Reject symlinks, special files, and oversized payloads."""
    st = path.lstat()
    if not stat.S_ISREG(st.st_mode) or st.st_size > limit:
        raise ValueError(f"not a bounded regular file: {path}")
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    if len(data) != st.st_size or len(data) > limit:
        raise ValueError(f"file changed while reading: {path}")
    return data


def native_host():
    machine = platform.machine().lower()
    system = platform.system()
    if system == "Darwin" and machine == "arm64":
        return "macOS-arm64"
    if system == "Linux" and machine in ("x86_64", "amd64"):
        return "Linux-x64"
    raise ValueError(f"unsupported native host: {system} {machine}")


def validate_binary_header(data, target):
    """Only native 64-bit little-endian executables; no universal/fat inputs."""
    if target == "Linux-x64":
        if len(data) < 64 or data[:7] != b"\x7fELF\x02\x01\x01":
            raise ValueError("expected 64-bit little-endian ELF")
        kind, machine, version = struct.unpack_from("<HHI", data, 16)
        ehsize, phentsize, phnum = struct.unpack_from("<HHH", data, 52)
        phoff = struct.unpack_from("<Q", data, 32)[0]
        if (kind not in (2, 3) or machine != 62 or version != 1
                or ehsize != 64 or phentsize != 56 or not phnum
                or phoff < 64 or phoff + phentsize * phnum > len(data)):
            raise ValueError("expected x86-64 ELF executable or PIE")
    elif target == "macOS-arm64":
        if len(data) < 32 or data[:4] != b"\xcf\xfa\xed\xfe":
            raise ValueError("expected thin little-endian Mach-O 64")
        cpu, _, kind, ncmds, sizeofcmds = struct.unpack_from("<IIIII", data, 4)
        if (cpu != 0x0100000C or kind != 2 or not ncmds
                or sizeofcmds < 8 * ncmds or sizeofcmds + 32 > len(data)):
            raise ValueError("expected ARM64 Mach-O executable")
    else:
        raise ValueError("unknown platform")


def validate_binary(binary, target):
    if target != native_host():
        raise ValueError("package platform must match native build host")
    data = read_regular(binary, MAX_BINARY)
    if not binary.stat().st_mode & 0o111:
        raise ValueError("binary is not executable")
    validate_binary_header(data, target)
    # Caller supplies a trusted local build. Syntax/architecture/version checks
    # are not authentication and do not make other executables safe to run.
    result = subprocess.run(
        [str(binary.absolute()), "--version"], capture_output=True,
        check=True, timeout=15,
    )
    if result.stdout != VERSION_STDOUT or result.stderr:
        raise ValueError("binary is not the expected IR1–IR5 Genesis preview")
    if read_regular(binary, MAX_BINARY) != data:
        raise ValueError("binary changed during validation")
    return data


def zip_entry(name):
    info = zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0))
    info.create_system = 3  # Unix
    info.external_attr = (stat.S_IFREG | (0o755 if name == BINARY_PATH else 0o644)) << 16
    info.compress_type = zipfile.ZIP_STORED  # deterministic across zlib/platform versions
    return info


def build_package(binary, target, commit, out_dir, *, root=ROOT):
    if target not in PLATFORMS or not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise ValueError("expected supported platform and lowercase 40-hex commit")
    archive_name = f"DUR-Genesis-{VERSION}-{target}.zip"
    archive = out_dir / archive_name
    sidecar = archive.with_suffix(".zip.sha256")
    out_dir.mkdir(parents=True, exist_ok=True)
    if os.path.lexists(archive) or os.path.lexists(sidecar):
        raise FileExistsError("archive or checksum already exists; choose a fresh directory")
    payload = {BINARY_PATH: validate_binary(binary, target)}
    for entry in PAYLOAD:
        p = root / entry
        if p.resolve() != root.resolve() / entry:
            raise ValueError(f"payload must not traverse symlinks: {entry}")
        payload[entry] = read_regular(p, MAX_TEXT)
    manifest = {
        "schema": SCHEMA, "version": VERSION, "platform": target,
        "commit": commit,
        "files": {name: {"sha256": digest(data), "size": len(data)}
                  for name, data in payload.items()},
    }
    payload[MANIFEST_PATH] = (json.dumps(manifest, sort_keys=True, indent=2) + "\n").encode()
    # Construct privately, then publish by no-overwrite hard link (same FS).
    # If publishing the second file fails, withdraw only our own first link.
    with tempfile.TemporaryDirectory(prefix=".genesis-package-", dir=out_dir) as temporary:
        temp = Path(temporary)
        pending_zip = temp / archive_name
        pending_sum = temp / sidecar.name
        with zipfile.ZipFile(pending_zip, "x", allowZip64=False) as zf:
            for name in sorted(payload):
                zf.writestr(zip_entry(name), payload[name])
        with pending_zip.open("rb") as stream:
            checksum = hashlib.sha256()
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                checksum.update(chunk)
        pending_sum.write_text(f"{checksum.hexdigest()}  {archive_name}\n", encoding="ascii")
        os.link(pending_zip, archive)
        try:
            os.link(pending_sum, sidecar)
        except OSError:
            if archive.exists() and os.path.samefile(archive, pending_zip):
                archive.unlink()
            raise
    return archive, sidecar


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", required=True, type=Path, help="trusted locally built executable")
    parser.add_argument("--platform", required=True, choices=PLATFORMS)
    parser.add_argument("--commit", required=True, help="source commit asserted by builder")
    parser.add_argument("--out-dir", required=True, type=Path)
    args = parser.parse_args()
    try:
        for path in build_package(args.binary, args.platform, args.commit, args.out_dir):
            print(path)
    except (OSError, ValueError, subprocess.SubprocessError) as err:
        parser.exit(1, f"package: {err}\n")


if __name__ == "__main__":
    main()
