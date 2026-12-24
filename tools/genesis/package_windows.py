#!/usr/bin/env python3
"""Build a native Windows x64 portable Genesis development preview.

Only package trusted locally built executables. The version and PE checks are
not authentication, malware detection or a proof of build provenance. The
commit is declared by the builder. This is not a signed Windows installer.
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
PLATFORM = "Windows-x64"
BINARY_PATH = "bin/dur-genesis.exe"
MANIFEST_PATH = "MANIFEST.json"
PAYLOAD = (
    "LICENSE",
    "THIRD_PARTY_NOTICES.txt",
    "README.md",
    "docs/GENESIS-QUICKSTART-RU.md",
    "docs/GENESIS-WINDOWS-PREVIEW-RU.md",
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
)
MAX_BINARY = 128 * 1024 * 1024
MAX_TEXT = 2 * 1024 * 1024


def digest(data):
    return hashlib.sha256(data).hexdigest()


def read_regular(path, limit):
    st = path.lstat()
    # Windows file reparse points (symlinks, junctions) are not payloads.
    reparse = getattr(st, "st_file_attributes", 0) & 0x400
    if not stat.S_ISREG(st.st_mode) or reparse or st.st_size > limit:
        raise ValueError(f"not a bounded regular file: {path}")
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    if len(data) != st.st_size or len(data) > limit:
        raise ValueError(f"file changed while reading: {path}")
    return data


def native_host():
    if platform.system() != "Windows" or platform.machine().lower() not in ("amd64", "x86_64"):
        raise ValueError("package requires a native Windows x64 build host")
    # Do not mistake x64 emulation on an ARM64 Windows host for native x64.
    # IsWow64Process2 is available on supported Windows 10/11 versions.
    import ctypes
    from ctypes import wintypes

    try:
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        get_current_process = kernel32.GetCurrentProcess
        get_current_process.argtypes = []
        get_current_process.restype = wintypes.HANDLE
        query = kernel32.IsWow64Process2
        query.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.USHORT),
                          ctypes.POINTER(wintypes.USHORT)]
        query.restype = wintypes.BOOL
        process_machine = wintypes.USHORT()
        native_machine = wintypes.USHORT()
        if not query(get_current_process(), ctypes.byref(process_machine), ctypes.byref(native_machine)):
            raise ValueError("could not establish native Windows machine")
    except (AttributeError, OSError) as exc:
        raise ValueError("native Windows machine query unavailable") from exc
    if process_machine.value != 0 or native_machine.value != 0x8664:
        raise ValueError("Windows x64 preview requires native AMD64, not an emulated host")
    return PLATFORM


def pe_require(ok, message):
    if not ok:
        raise ValueError(message)


def validate_binary_header(data):
    """Check a bounded subset of PE32+ layout before running the trusted build.

    This is not a full PE loader/validator and makes no authenticity claim.
    """
    pe_require(len(data) >= 64 and data[:2] == b"MZ", "expected DOS MZ header")
    pe = struct.unpack_from("<I", data, 0x3c)[0]
    pe_require(64 <= pe <= len(data) - 24 and data[pe:pe+4] == b"PE\0\0",
               "missing or truncated PE signature")
    machine, sections, _, _, _, optlen, characteristics = struct.unpack_from("<HHIIIHH", data, pe+4)
    pe_require(machine == 0x8664 and 1 <= sections <= 96 and characteristics & 2 != 0
               and characteristics & (0x100 | 0x2000) == 0,
               "expected executable AMD64 image, not 32-bit image or DLL")
    opt = pe + 24
    table = opt + optlen
    stop = table + 40 * sections
    pe_require(112 <= optlen <= 240 and stop <= len(data), "truncated PE optional header or section table")
    magic, = struct.unpack_from("<H", data, opt)
    pe_require(magic == 0x20b, "expected PE32+ optional header")
    entry, = struct.unpack_from("<I", data, opt+16)
    section_align, file_align = struct.unpack_from("<II", data, opt+32)
    image_size, header_size = struct.unpack_from("<II", data, opt+56)
    subsystem, = struct.unpack_from("<H", data, opt+68)
    ndirs, = struct.unpack_from("<I", data, opt+108)
    pe_require(subsystem == 3 and ndirs <= 16 and optlen == 112 + 8*ndirs,
               "expected console PE32+ with bounded directory count")
    pe_require(512 <= file_align <= 65536 and file_align & (file_align-1) == 0
               and section_align >= file_align and section_align & (section_align-1) == 0
               and stop <= header_size <= len(data) and header_size % file_align == 0
               and 0 < header_size < image_size and image_size % section_align == 0
               and header_size <= entry < image_size,
               "invalid PE image layout or entry point")
    raw_ranges, virtual_ranges = [], []
    entry_found = False
    for i in range(sections):
        sf = table + 40*i
        virtual_size, rva, raw_size, raw_ptr = struct.unpack_from("<IIII", data, sf+8)
        flags, = struct.unpack_from("<I", data, sf+36)
        extent = max(virtual_size, raw_size)
        pe_require(extent > 0 and rva >= header_size and rva % section_align == 0
                   and rva + extent <= image_size, "invalid PE virtual section range")
        virtual_ranges.append((rva,rva+extent))
        if raw_size:
            pe_require(raw_ptr >= header_size and raw_ptr % file_align == 0
                       and raw_size % file_align == 0 and raw_ptr+raw_size <= len(data),
                       "invalid PE raw section range")
            raw_ranges.append((raw_ptr,raw_ptr+raw_size))
        if flags & 0x20000000 and flags & 0x20 and rva <= entry < rva+min(raw_size,virtual_size):
            entry_found = True
    for ranges in (raw_ranges,virtual_ranges):
        ordered = sorted(ranges)
        pe_require(all(a[1]<=b[0] for a,b in zip(ordered,ordered[1:])),
                   "overlapping PE sections")
    pe_require(entry_found, "PE entry is not in executable file-backed code")


def validate_binary(binary):
    if native_host() != PLATFORM:
        raise ValueError("unexpected build host")
    if binary.suffix.lower() != ".exe":
        raise ValueError("expected a local .exe binary")
    data = read_regular(binary, MAX_BINARY)
    validate_binary_header(data)
    # Caller supplies a trusted local build; executing --version does not make
    # a downloaded/malicious binary safe. Check exact version, tolerate only
    # LF vs CRLF terminal encoding (Windows redirected stdout may use CRLF).
    result = subprocess.run([str(binary.absolute()), "--version"],
                            capture_output=True, check=True, timeout=15)
    if result.stdout not in (VERSION_STDOUT, VERSION_STDOUT[:-1]+b"\r\n") or result.stderr:
        raise ValueError("binary is not the expected IR1–IR7 Genesis preview")
    if read_regular(binary, MAX_BINARY) != data:
        raise ValueError("binary changed during validation")
    return data


def zip_entry(name):
    info = zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0))
    info.create_system = 3
    info.external_attr = (stat.S_IFREG | (0o755 if name == BINARY_PATH else 0o644)) << 16
    info.compress_type = zipfile.ZIP_STORED
    return info


def build_package(binary, commit, out_dir, *, root=ROOT):
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise ValueError("expected lowercase 40-hex commit")
    archive_name = f"DUR-Genesis-{VERSION}-{PLATFORM}.zip"
    archive = out_dir / archive_name
    sidecar = archive.with_suffix(".zip.sha256")
    out_dir.mkdir(parents=True, exist_ok=True)
    if os.path.lexists(archive) or os.path.lexists(sidecar):
        raise FileExistsError("archive or checksum already exists; choose a fresh directory")
    payload = {BINARY_PATH: validate_binary(binary)}
    for entry in PAYLOAD:
        p = root / entry
        if p.resolve() != root.resolve() / entry:
            raise ValueError(f"payload must not traverse symlinks: {entry}")
        payload[entry] = read_regular(p, MAX_TEXT)
    manifest = {
        "schema": SCHEMA, "version": VERSION, "platform": PLATFORM, "commit": commit,
        "files": {name: {"sha256": digest(data), "size": len(data)}
                  for name,data in payload.items()},
    }
    payload[MANIFEST_PATH] = (json.dumps(manifest, sort_keys=True, indent=2)+"\n").encode()
    # Publish using same-volume no-overwrite hard links. On NTFS, creating a
    # hard link fails if the destination exists. If hard links are unavailable,
    # fail closed instead of falling back to a truncating copy.
    with tempfile.TemporaryDirectory(prefix=".genesis-win-package-", dir=out_dir) as temporary:
        temp = Path(temporary)
        pending_zip = temp / archive_name
        pending_sum = temp / sidecar.name
        with zipfile.ZipFile(pending_zip, "x", allowZip64=False) as zf:
            for name in sorted(payload):
                zf.writestr(zip_entry(name), payload[name])
        with pending_zip.open("rb") as stream:
            checksum = hashlib.sha256()
            for chunk in iter(lambda: stream.read(1024*1024), b""):
                checksum.update(chunk)
        # Bytes, not text mode: Windows must not introduce CRLF into sidecar.
        pending_sum.write_bytes(f"{checksum.hexdigest()}  {archive_name}\n".encode("ascii"))
        os.link(pending_zip, archive)
        try:
            os.link(pending_sum, sidecar)
        except OSError:
            if archive.exists() and os.path.samefile(archive, pending_zip):
                archive.unlink()
            raise
    return archive,sidecar


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", required=True, type=Path, help="trusted locally built .exe")
    parser.add_argument("--commit", required=True, help="source commit asserted by builder")
    parser.add_argument("--out-dir", required=True, type=Path)
    args = parser.parse_args()
    try:
        for path in build_package(args.binary,args.commit,args.out_dir):
            print(path)
    except (OSError,ValueError,subprocess.SubprocessError) as err:
        parser.exit(1,f"package_windows: {err}\n")


if __name__ == "__main__":
    main()
