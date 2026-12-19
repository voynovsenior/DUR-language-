#!/usr/bin/env python3
"""Build, inspect, and link pinned scalar providers on supported native hosts."""
import argparse
import io
import json
import os
from pathlib import Path
import platform
import re
import shutil
import struct
import subprocess
import sys
import tempfile
from zipfile import BadZipFile, ZIP_STORED, ZipFile

from dur_workspace import (MAX_NATIVE, ZIP_TIMESTAMP, canonical, check_pin, create_bundle,
                           keys, object_pairs, pin_bytes, read, require, zip_attr)

TARGETS = {
    "linux-x86_64-gnu": ("x86_64", 62, "x86_64-unknown-linux-gnu"),
    "linux-aarch64-gnu": ("aarch64", 183, "aarch64-unknown-linux-gnu"),
    "macos-arm64": ("arm64", 0x0100000C, "aarch64-apple-darwin"),
    "macos-x64": ("x86_64", 0x01000007, "x86_64-apple-darwin"),
    "windows-x64-msvc": ("x86_64", 0x8664, "x86_64-pc-windows-msvc"),
}
NATIVE_TARGETS = {
    ("linux", "x86_64"): "linux-x86_64-gnu",
    ("linux", "aarch64"): "linux-aarch64-gnu",
    ("darwin", "arm64"): "macos-arm64",
    ("darwin", "x86_64"): "macos-x64",
    ("win32", "AMD64"): "windows-x64-msvc",
    ("win32", "x86_64"): "windows-x64-msvc",
}
MSVC = "windows-x64-msvc"
MACH_SUBTYPES = {"macos-arm64": 0, "macos-x64": 3}
LIMITS = {"module.duri": 24 * 1024, "module.h": 64 * 1024,
          "module.o": 8 * 1024 * 1024, "receipt.json": 4096}
MAX_ARCHIVE = sum(LIMITS.values()) + 4096
MAX_SOURCE = 64 * 1024


def executable(name):
    selected = shutil.which(os.fspath(name))
    require(selected is not None, "trusted tool not found: " + os.fspath(name))
    return Path(selected).resolve(strict=True)


def command(args, work, expected=None):
    value = subprocess.run(args, cwd=work, capture_output=True, check=False, timeout=180)
    require(value.returncode == 0,
            f"{Path(args[0]).name} failed ({value.returncode}): "
            + value.stderr.decode("utf-8", errors="replace").strip())
    if expected is not None:
        require(value.stdout in (expected, expected.replace(b"\n", b"\r\n")) and not value.stderr,
                "unexpected contract verifier response")
    return value.stdout


def receipt(target, namespace, compiler_pin, source_pin, payloads):
    return canonical(dict(format="dur-provider-object-v1", target=target, namespace=namespace,
                          compiler_pin=compiler_pin, source_pin=source_pin,
                          files={name: pin_bytes(data) for name, data in payloads.items()}))


def build(args):
    compiler_data = read(executable(args.compiler), MAX_NATIVE)
    source = read(args.provider, MAX_SOURCE)
    contract = read(args.expected, LIMITS["module.duri"])
    with tempfile.TemporaryDirectory(prefix="dur-compile-provider-") as directory:
        work = Path(directory)
        compiler = work / ("dur-next.exe" if os.name == "nt" else "dur-next")
        compiler.write_bytes(compiler_data)
        compiler.chmod(0o700)
        (work / "provider.dur").write_bytes(source)
        (work / "expected.duri").write_bytes(contract)
        command([compiler, "build-interface-object", "--target", args.target,
                 "provider.dur", "expected.duri", args.namespace, "compiled"], work)
        files = {name: read(work / "compiled" / name, limit)
                 for name, limit in LIMITS.items() if name != "receipt.json"}
    require(files["module.duri"] == contract, "compiled provider contract differs from expected")
    files["receipt.json"] = receipt(args.target, args.namespace, pin_bytes(compiler_data), pin_bytes(source), files)
    return create_bundle(args.output, files, with_pin=True)


def verified_members(path, pin, expected, target, namespace):
    check_pin(pin, "provider artifact")
    raw = read(path, MAX_ARCHIVE)
    require(pin_bytes(raw) == pin, "provider artifact pin mismatch")
    # Reject large/ambiguous central directories before indexing ZIP entries.
    eocd = struct.Struct("<4s4H2IH")
    require(len(raw) >= eocd.size, "invalid provider ZIP directory")
    magic, disk, indexed, local_count, count, size, offset, comment = eocd.unpack_from(raw, len(raw) - eocd.size)
    require(magic == b"PK\x05\x06" and (disk, indexed, local_count, count, comment) == (0, 0, 4, 4, 0)
            and 4 * 46 <= size <= 4 * (46 + 32) and offset + size == len(raw) - eocd.size,
            "invalid provider ZIP directory")
    with ZipFile(io.BytesIO(raw)) as archive:
        infos = archive.infolist()
        require([entry.orig_filename for entry in infos] == sorted(LIMITS), "unexpected provider ZIP inventory")
        for entry in infos:
            require(entry.compress_type == ZIP_STORED and entry.flag_bits == 0
                    and entry.orig_filename == entry.filename
                    and 0 < entry.file_size <= LIMITS[entry.orig_filename]
                    and entry.compress_size == entry.file_size and entry.create_system == 3
                    and entry.date_time == ZIP_TIMESTAMP and entry.external_attr == zip_attr(entry.filename, ())
                    and not entry.extra and not entry.comment,
                    "invalid provider ZIP member: " + entry.orig_filename)
        files = {name: archive.read(name) for name in LIMITS}
    require(files["module.duri"] == expected, "provider does not match expected interface")
    stamp = files.pop("receipt.json")
    obj = json.loads(stamp.decode("ascii"), object_pairs_hook=object_pairs)
    keys(obj, "format target namespace compiler_pin source_pin files", "provider receipt")
    check_pin(obj["compiler_pin"], "provider compiler")
    check_pin(obj["source_pin"], "provider source")
    require(stamp == receipt(target, namespace, obj["compiler_pin"], obj["source_pin"], files),
            "provider receipt does not match target, namespace or member bytes")
    return files


def native_target():
    return NATIVE_TARGETS.get((sys.platform, platform.machine()))


def inspect_artifact(args):
    # Inspection is portable and deliberately needs no rustc, C driver or nm.
    compiler = executable(args.compiler)
    expected = read(args.expected, LIMITS["module.duri"])
    files = verified_members(args.artifact, args.artifact_pin, expected, args.target, args.namespace)
    with tempfile.TemporaryDirectory(prefix="dur-inspect-provider-") as directory:
        work = Path(directory)
        for name in ("module.duri", "module.o"):
            (work / name).write_bytes(files[name])
        command([compiler, "verify-interface-object", "--target", args.target,
                 "module.duri", args.namespace, "module.o"], work, b"OK (provider object verified)\n")
    proof = dict(format="dur-provider-inspection-v1", target=args.target, namespace=args.namespace,
                 artifact_pin=args.artifact_pin, interface_pin=pin_bytes(expected),
                 object_pin=pin_bytes(files["module.o"]))
    return canonical(proof).decode("ascii").rstrip("\n")


def rust_driver():
    # Keep the rustc proxy basename: resolving a rustup symlink would run
    # the rustup CLI rather than selecting its pinned rustc toolchain.
    rustc = shutil.which("rustc")
    require(rustc is not None, "trusted tool not found: rustc")
    return Path(rustc).absolute()


def compile_dur(driver, work, target, linker, objects, symbols=()):
    common = [driver, "--edition=2021", "--target", TARGETS[target][2],
              "-C", "panic=abort", "-C", "overflow-checks=yes", "-C", "opt-level=2"]
    command([*common, "--crate-name", "dur_provider_bridge", "--crate-type", "rlib",
             "lowered/bridge.rs", "-o", "libdur_provider_bridge.rlib"], work)
    link_args = [arg for path in objects for arg in ("-C", "link-arg=" + path)]
    link_args.extend(("-C", "linker=" + os.fspath(linker)))
    retain = "link-arg=-Wl,-u,_" if target in MACH_SUBTYPES else "link-arg=-Wl,--undefined="
    if symbols:
        link_args.extend(arg for symbol in symbols for arg in ("-C", retain + symbol))
    if target == MSVC:
        link_args.extend(("-C", "link-arg=/MACHINE:X64", "-C", "link-arg=/INCREMENTAL:NO"))
    elif target not in MACH_SUBTYPES:
        link_args.extend(("-C", "link-arg=-Wl,-z,noexecstack"))
    command([*common, "--crate-name", "dur_consumer", "lowered/consumer.rs",
             "--extern", "dur_provider_bridge=libdur_provider_bridge.rlib",
             *link_args, "-o", "program.exe" if target == MSVC else "program"], work)


def publish_program(work, output, target):
    program = work / ("program.exe" if target == MSVC else "program")
    require(program.is_file() and 64 <= program.stat().st_size <= MAX_NATIVE, "missing or oversized linker result")
    with program.open("rb") as file:
        header = file.read(64)
    if target == MSVC:
        require(len(header) == 64 and header.startswith(b"MZ"), "linked program is not a PE32+ executable")
        offset = struct.unpack_from("<I", header, 60)[0]
        require(64 <= offset <= min(1024 * 1024, program.stat().st_size - 26), "invalid linked PE header offset")
        with program.open("rb") as file:
            file.seek(offset)
            pe = file.read(26)
        require(len(pe) == 26 and pe.startswith(b"PE\0\0")
                and struct.unpack_from("<H", pe, 4)[0] == TARGETS[target][1]
                and struct.unpack_from("<H", pe, 20)[0] >= 112
                and struct.unpack_from("<H", pe, 22)[0] & 0x2002 == 0x0002
                and struct.unpack_from("<H", pe, 24)[0] == 0x20B,
                "linked PE32+ executable does not match the requested AMD64 target")
    elif target in MACH_SUBTYPES:
        require(len(header) == 64 and struct.unpack_from("<4I", header) == (0xFEEDFACF, TARGETS[target][1], MACH_SUBTYPES[target], 2),
                "linked Mach-O executable does not match the requested macOS target")
    else:
        require(len(header) == 64 and header.startswith(b"\x7fELF\x02\x01\x01")
                and struct.unpack_from("<HH", header, 16) in ((2, TARGETS[target][1]), (3, TARGETS[target][1])),
                "linked ELF machine does not match the requested provider target")
    try:
        os.link(program, output)
    except FileExistsError as err:
        raise ValueError("link destination already exists") from err


def linker_for(args, work):
    arch = TARGETS[args.target][0]
    native = native_target()
    if args.target == MSVC:
        require(native == MSVC, "MSVC linking requires native Windows x64; cross COFF inspection is available")
        require(os.environ.get("VSCMD_ARG_TGT_ARCH", "").lower() == "x64",
                "MSVC linking requires the Visual Studio x64 developer prompt")
        selected = shutil.which(os.fspath(args.linker or "link.exe"))
        require(selected is not None and Path(selected).name.lower() == "link.exe",
                "trusted MSVC x64 link.exe not found")
        return Path(selected).absolute()
    require(args.target == native or (sys.platform == "linux" and args.target not in MACH_SUBTYPES),
            "macOS linking requires a matching native Mac host and SDK; cross-object inspection is available")
    name = args.linker or ("cc" if args.target == native else arch + "-linux-gnu-gcc")
    selected = shutil.which(os.fspath(name))
    require(selected is not None, "trusted link driver not found: " + os.fspath(name))
    # Keep target-selecting symlink basenames (including a native Apple cc).
    driver = Path(selected).absolute()
    machine = command([driver, "-dumpmachine"], work).decode("ascii").strip()
    if args.target in MACH_SUBTYPES:
        cpu = r"(?:arm64|aarch64)" if args.target == "macos-arm64" else "x86_64"
        pattern = cpu + r"-apple-darwin(?:[0-9]+(?:\.[0-9]+)*)?"
        label = "Apple"
    else:
        pattern = re.escape(arch) + r"(?:-[A-Za-z0-9_]+)?-linux-gnu"
        label = "GNU"
    require(re.fullmatch(pattern, machine),
            f"{label} link driver target mismatch: expected {args.target}, got {machine!r}")
    return driver


def link(args):
    require(not os.path.lexists(args.output), "link destination already exists")
    # Resolve trusted tools before changing cwd to the private build directory.
    compiler = executable(args.compiler)
    dur = args.action == "link-dur"
    if args.target == MSVC:
        require(dur, "Windows MSVC currently supports only single-provider link-dur")
        require(args.output.suffix.lower() == ".exe", "Windows MSVC output must end in .exe")
    expected = read(args.expected, LIMITS["module.duri"])
    consumer = args.consumer.absolute() if dur else read(args.consumer, MAX_SOURCE)
    files = verified_members(args.artifact, args.artifact_pin, expected, args.target, args.namespace)
    # Stage beside the output to allow same-filesystem no-clobber publication.
    with tempfile.TemporaryDirectory(prefix=".dur-link-provider-", dir=args.output.parent) as directory:
        work = Path(directory).resolve(strict=True)
        for name, data in files.items():
            (work / name).write_bytes(data)
        command([compiler, "verify-interface-object", "--target", args.target,
                 "module.duri", args.namespace, "module.o"],
                work, b"OK (provider object verified)\n")
        linker = linker_for(args, work)
        driver = rust_driver() if dur else linker
        if dur:
            command([compiler, "emit-provider-consumer", consumer, "module.duri", args.namespace, "lowered"], work)
            obj = "module.obj" if args.target == MSVC else "module.o"
            if args.target == MSVC:
                (work / "module.o").rename(work / obj)
            compile_dur(driver, work, args.target, linker, [obj])
        else:
            (work / "consumer.c").write_bytes(consumer)
            command([driver, "-std=c11", "-Wall", "-Wextra", "-Werror", "-fPIE", "-c",
                     "consumer.c", "-o", "consumer.o"], work)
            flags = [] if args.target in MACH_SUBTYPES else ["-pie", "-Wl,-z,noexecstack"]
            command([driver, *flags, "consumer.o", "module.o", "-o", "program"], work)
        publish_program(work, args.output, args.target)
    return "linked"


MAX_PROVIDERS = 16
MAX_LINK_OBJECT_BYTES = 64 * 1024 * 1024
SYMBOL = re.compile(r"dur_provider_v1_[a-zA-Z0-9_]{1,500}\Z")


def inventory(path, providers):
    raw = read(path, 1024 * 1024).decode("ascii")
    require(raw.endswith("\n"), "invalid provider inventory terminator")
    lines = raw[:-1].split("\n")
    require(lines[0] == "DUR-PROVIDER-BINDINGS-1", "unknown provider inventory format")
    require(lines[1:] == sorted(set(lines[1:])), "provider inventory is not canonical")
    exports = {module: [] for module in providers}
    symbols = set()
    for line in lines[1:]:
        fields = line.split("\t")
        require(len(fields) == 3, "invalid provider inventory row")
        module, namespace, symbol = fields
        require(module in providers and providers[module]["namespace"] == namespace
                and SYMBOL.fullmatch(symbol) and symbol not in symbols, "conflicting provider export inventory")
        exports[module].append(symbol)
        symbols.add(symbol)
    require(all(exports.values()), "missing provider exports from linked interface")
    return exports, sorted(symbols)


def confirm_symbols(nm, work, expected, target):
    options = ["-g", "-U", "-P"] if target in MACH_SUBTYPES else ["-g", "--defined-only", "--format=posix"]
    listing = command([nm, *options, "program"], work)
    prefix = b"_dur_provider_v1_" if target in MACH_SUBTYPES else b"dur_provider_v1_"
    actual = set()
    for line in listing.splitlines():
        fields = line.split()
        if not fields or not fields[0].startswith(prefix):
            continue
        name = fields[0][1 if target in MACH_SUBTYPES else 0:].decode("ascii")
        require(len(fields) >= 3 and fields[1] == b"T" and name not in actual,
                "linked provider symbol is duplicate or not a global function: " + name)
        actual.add(name)
    require(actual == set(expected), "linked provider export inventory does not match the checked imports")


def link_many(args):
    require(args.target != MSVC, "Windows MSVC currently supports only single-provider link-dur")
    require(not os.path.lexists(args.output), "link destination already exists")
    require(2 <= len(args.provider) <= MAX_PROVIDERS, "provide 2..=16 separately pinned providers")
    compiler, driver = executable(args.compiler), rust_driver()
    arch = TARGETS[args.target][0]
    nm = executable(args.nm or ("nm" if args.target == native_target() or args.target in MACH_SUBTYPES else arch + "-linux-gnu-nm"))
    with tempfile.TemporaryDirectory(prefix=".dur-link-providers-", dir=args.output.parent) as directory:
        work = Path(directory).resolve(strict=True)
        providers, paths = {}, {}
        total = 0
        for index, (expected, namespace, artifact, artifact_pin) in enumerate(args.provider):
            contract = read(Path(expected), LIMITS["module.duri"])
            files = verified_members(Path(artifact), artifact_pin, contract, args.target, namespace)
            total += len(files["module.o"])
            require(total <= MAX_LINK_OBJECT_BYTES, "combined provider object bytes exceed 64 MiB")
            relative = Path(f"provider-{index:02}")
            stage = work / relative
            stage.mkdir()
            for name, data in files.items():
                (stage / name).write_bytes(data)
            interface, obj = (relative / name for name in ("module.duri", "module.o"))
            command([compiler, "verify-interface-object", "--target", args.target,
                     interface, namespace, obj],
                    work, b"OK (provider object verified)\n")
            # The native verifier above parsed the exact staged contract;
            # use its canonical module line only to key this link receipt.
            module = contract.split(b"\n", 2)[1].decode("ascii")
            require(module not in providers, "duplicate provider module binding for " + module)
            providers[module] = dict(module=module, namespace=namespace, artifact_pin=artifact_pin,
                                     contract_pin=pin_bytes(contract), object_pin=pin_bytes(files["module.o"]))
            paths[module] = (interface, str(obj))
        linker = linker_for(args, work)
        ordered = sorted(providers)
        descriptors = [item for name in ordered for item in (paths[name][0], providers[name]["namespace"])]
        command([compiler, "emit-provider-consumer-set", args.consumer.absolute(), "lowered", *descriptors], work)
        exports, symbols = inventory(work / "lowered" / "provider-exports.tsv", providers)
        compile_dur(driver, work, args.target, linker, [paths[module][1] for module in ordered], symbols)
        confirm_symbols(nm, work, symbols, args.target)
        binary_pin = pin_bytes(read(work / "program", MAX_NATIVE))
        proof = canonical(dict(format="dur-multi-provider-link-v1", target=args.target, binary_pin=binary_pin,
                               providers=[dict(providers[name], exports=exports[name]) for name in ordered]))
        publish_program(work, args.output, args.target)
    return proof.decode("ascii").rstrip("\n")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    producer = sub.add_parser("build")
    producer.add_argument("provider", type=Path)
    producer.add_argument("expected", type=Path)
    producer.add_argument("namespace")
    producer.add_argument("output", type=Path)
    producer.add_argument("--compiler", default="dur-next")
    producer.add_argument("--target", choices=TARGETS)
    for action in ("link", "link-dur"):
        consumer = sub.add_parser(action)
        consumer.add_argument("expected", type=Path)
        consumer.add_argument("namespace")
        consumer.add_argument("artifact", type=Path)
        consumer.add_argument("consumer", type=Path)
        consumer.add_argument("output", type=Path)
        consumer.add_argument("--artifact-pin", required=True)
        consumer.add_argument("--compiler", default="dur-next")
        consumer.add_argument("--target", choices=TARGETS)
        consumer.add_argument("--linker")
    many = sub.add_parser("link-dur-many")
    many.add_argument("consumer", type=Path)
    many.add_argument("output", type=Path)
    many.add_argument("--provider", action="append", nargs=4, required=True,
                      metavar=("EXPECTED", "NAMESPACE", "ARTIFACT", "PIN"))
    many.add_argument("--compiler", default="dur-next")
    many.add_argument("--target", choices=TARGETS)
    many.add_argument("--linker")
    many.add_argument("--nm")
    inspect = sub.add_parser("inspect")
    inspect.add_argument("expected", type=Path)
    inspect.add_argument("namespace")
    inspect.add_argument("artifact", type=Path)
    inspect.add_argument("--target", choices=TARGETS, required=True)
    inspect.add_argument("--artifact-pin", required=True)
    inspect.add_argument("--compiler", default="dur-next")
    args = parser.parse_args(argv)
    if args.action != "inspect":
        native = native_target()
        require(native is not None, "provider builds require a supported Linux GNU, macOS, or Windows x64 MSVC host")
        args.target = args.target or native
    action = {"build": build, "link": link, "link-dur": link,
              "link-dur-many": link_many, "inspect": inspect_artifact}[args.action]
    print(action(args))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RecursionError, BadZipFile, subprocess.TimeoutExpired) as err:
        sys.exit("DUR provider: " + str(err))
