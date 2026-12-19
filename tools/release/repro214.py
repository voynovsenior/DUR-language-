#!/usr/bin/env python3
"""Build a fresh DUR distribution or compare independent per-host evidence."""
import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import platform
import re
import subprocess
import sys
import tempfile
from zipfile import ZipFile
import zlib

ROOT = Path(__file__).resolve().parents[2]
PIN = "1.100.1"
PROFILE = "dur214-repro-v1"
VARIANTS = {
    "Linux-x64": "x86_64-unknown-linux-gnu",
    "macOS-arm64": "aarch64-apple-darwin",
    "macOS-x64": "x86_64-apple-darwin",
    "Windows-x64": "x86_64-pc-windows-msvc",
}


def cmd(args, cwd=ROOT, env=None, capture=False):
    p = subprocess.run([str(x) for x in args], cwd=cwd, env=env, check=False,
                       capture_output=capture, stdin=subprocess.DEVNULL,
                       text=True, errors="replace", timeout=900)
    if p.returncode:
        tail = f": {p.stderr[-1400:].strip()}" if capture else ""
        raise ValueError(f"{Path(args[0]).name} exited {p.returncode}{tail}")
    return p.stdout.strip() if capture else None


def require(condition, message):
    if not condition:
        raise ValueError(message)


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8", newline="\n") as out:
        json.dump(data, out, indent=2, sort_keys=True)
        out.write("\n")


def digest(raw):
    return {"size": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}


def fresh_sources(temp, commit, *, export=None):
    archive = temp / "sources.zip"
    if export is None:
        cmd(["git", "archive", "--format=zip", "--output", archive, commit])
    else:
        export(archive, commit)
    src = temp / "checkout"
    src.mkdir()
    with ZipFile(archive) as z:
        names = set()
        for entry in z.infolist():
            name = PurePosixPath(entry.filename)
            key = entry.filename.rstrip("/").casefold()
            require(not (name.is_absolute() or "\\" in entry.filename or ":" in entry.filename
                         or ".." in name.parts or key in names
                         or (entry.external_attr >> 16) & 0o170000 == 0o120000),
                    "unsafe or ambiguous source archive entry")
            names.add(key)
        z.extractall(src)
    return src


def build_env(temp, src, rustbin, epoch, variant):
    env = {k: v for k, v in os.environ.items()
           if not k.upper().startswith(("RUSTC", "RUSTDOC", "CARGO_BUILD_", "CARGO_PROFILE_",
                                        "CARGO_TARGET_", "RUSTUP_TOOLCHAIN"))
           and k.upper() not in ("RUSTFLAGS", "CARGO_ENCODED_RUSTFLAGS", "LINK", "_LINK_")}
    cargo_home, target = temp / "cargo", temp / "target"
    # Cargo sees a fresh home + target directory on every lane. The pinned Rust
    # installation is read-only input to the build, not a Cargo build cache.
    remap = []
    for path, normal in ((temp, "/dur-build"), (cargo_home, "/dur-cargo"), (src, "/dur-src")):
        for spelling in sorted({str(path), path.as_posix()}):
            remap.append(f"--remap-path-prefix={spelling}={normal}")
    if variant == "Windows-x64":
        remap.append("-Clink-arg=/Brepro")
    env.update(PATH=str(rustbin) + os.pathsep + os.environ.get("PATH", ""),
               CARGO_HOME=str(cargo_home), CARGO_TARGET_DIR=str(target), CARGO_INCREMENTAL="0",
               CARGO_ENCODED_RUSTFLAGS="\x1f".join(remap), CARGO_NET_OFFLINE="true",
               SOURCE_DATE_EPOCH=epoch, TZ="UTC")
    return env, target


def fetch_compiler_deps(cargo, src, env):
    # This subprocess cannot alter the offline environment of the compilation.
    return cmd([cargo, "fetch", "--locked"], src, {**env, "CARGO_NET_OFFLINE": "false"},
               capture=True)


def platform_tooling(variant):
    if variant.startswith("macOS-"):
        commands = {"clang": ["cc", "--version"], "xcode": ["xcodebuild", "-version"],
                    "sdk": ["xcrun", "--show-sdk-version"]}
    elif variant.startswith("Linux-"):
        commands = {"cc": ["cc", "--version"], "ld": ["ld", "--version"]}
    else:
        commands = {}
    evidence = {k: cmd(args, capture=True) for k, args in commands.items()}
    if variant == "Windows-x64":
        vswhere = Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / (
            "Microsoft Visual Studio/Installer/vswhere.exe")
        if vswhere.is_file():
            install = cmd([vswhere, "-latest", "-products", "*", "-requires",
                           "Microsoft.VisualStudio.Component.VC.Tools.x86.x64",
                           "-property", "installationVersion"], capture=True)
            require(bool(install), "Visual Studio C++ toolchain not found")
            evidence["visual_studio"] = install
        else:
            require(not os.environ.get("GITHUB_ACTIONS"), "missing vswhere on hosted Windows runner")
            evidence["visual_studio"] = "not identified"
    return evidence


def build(args):
    version = getattr(args, "archive_version", "2.1.4-dev")
    commit = cmd(["git", "rev-parse", "HEAD"], capture=True)
    require(not args.commit or args.commit == commit, "checkout is not the requested commit")
    tree = cmd(["git", "rev-parse", "HEAD^{tree}"], capture=True)
    epoch = cmd(["git", "show", "-s", "--format=%ct", commit], capture=True)
    rustc = Path(cmd(["rustup", "which", "--toolchain", PIN, "rustc"], capture=True))
    cargo = Path(cmd(["rustup", "which", "--toolchain", PIN, "cargo"], capture=True))
    require(rustc.parent == cargo.parent, "rustc and Cargo come from different toolchains")
    rust_version = cmd([rustc, "-vV"], capture=True)
    cargo_version = cmd([cargo, "-V"], capture=True)
    require(f"release: {PIN}" in rust_version.splitlines()
            and f"host: {VARIANTS[args.variant]}" in rust_version.splitlines()
            and cargo_version.startswith(f"cargo {PIN} "),
            "Rust version or native host triple mismatch")
    with tempfile.TemporaryDirectory(prefix=f"dur214-{args.lane}-") as tmp:
        temp = Path(tmp).resolve()
        src = fresh_sources(temp, commit)
        env, target = build_env(temp, src, rustc.parent, epoch, args.variant)
        # Each clean lane fetches from its own exported lock before running
        # an offline build. No compiled target or cache is shared across lanes.
        fetch_compiler_deps(cargo, src, env)
        cmd([cargo, "build", "--release", "--bin", "dur-next", "--bin", "dur", "--locked", "--offline"], src, env)
        exe = target / "release" / ("dur-next.exe" if os.name == "nt" else "dur-next")
        vm = target / "release" / ("dur.exe" if os.name == "nt" else "dur")
        fetching = {**env, "CARGO_NET_OFFLINE": "false"}
        cmd([cargo, "fetch", "--manifest-path", "runtime/host/Cargo.toml", "--locked"], src, fetching)
        # Package smoke compiles DUR programs into its own directories. The build
        # settings that govern the CLI itself must not redirect that compilation.
        del env["CARGO_TARGET_DIR"]
        del env["CARGO_ENCODED_RUSTFLAGS"]
        cmd([sys.executable, src / "tools/next/package214.py", args.variant, exe, "--vm", vm, "--version", version], src, env)
        bundles = list((src / "dist-next").glob("*.zip"))
        require(len(bundles) == 1, "expected exactly one verified distribution")
        archive = bundles[0]
        with ZipFile(archive) as z:
            members = {n: digest(z.read(n)) for n in z.namelist()}
        archive_digest = digest(archive.read_bytes())
        cli_digest = digest(exe.read_bytes())
        require(members.get(f"{archive.stem}/{exe.name}") == cli_digest,
                "ZIP does not contain the measured executable")
        require(archive.with_suffix(".zip.sha256").read_text(encoding="ascii")
                == f"{archive_digest['sha256']}  {archive.name}\n", "packager checksum mismatch")
        report = {"schema": 1, "profile": profile_for_archive(version), "variant": args.variant, "lane": args.lane,
                  "commit": commit, "tree": tree, "source_date_epoch": epoch,
                  "build": {"rustc": rust_version, "cargo": cargo_version,
                            "linker_environment": platform_tooling(args.variant),
                            "image_os": os.environ.get("ImageOS", "local"),
                            "image_version": os.environ.get("ImageVersion", "local")},
                  "archive": {"name": archive.name, **archive_digest,
                              "members": members, "python": platform.python_version(),
                              "zlib": zlib.ZLIB_RUNTIME_VERSION},
                  "cli": cli_digest}
        write_json(args.output, report)
    print(f"{args.variant} lane {args.lane}: CLI and tested ZIP digests recorded")


def profile_for_archive(version):
    profiles = {"2.1.4-dev": PROFILE, "2.1.4": PROFILE,
                "2.1.5-dev": "dur215-dev-repro-v1", "2.1.5": "dur215-repro-v1"}
    require(version in profiles, "unknown archive version")
    return profiles[version]


def validate_record(report, variant, lane, commit, *, archive_version="2.1.4-dev"):
    require(type(report) is dict and report.get("schema") == 1 and report.get("profile") == profile_for_archive(archive_version),
            "unexpected evidence schema/profile")
    require((report.get("variant"), report.get("lane"), report.get("commit")) == (variant, lane, commit),
            "evidence variant/lane/commit mismatch")
    require(bool(re.fullmatch(r"[a-f0-9]{40}", report["tree"])), "invalid source tree")
    require(f"release: {PIN}" in report["build"]["rustc"].splitlines()
            and f"host: {VARIANTS[variant]}" in report["build"]["rustc"].splitlines(),
            "invalid pinned toolchain")
    require(type(report["archive"]["members"]) is dict and bool(report["archive"]["members"]),
            "invalid archive inventory")
    folder = f"DUR-Next-{archive_version}-{variant}"
    executable = "dur-next.exe" if variant == "Windows-x64" else "dur-next"
    require(report["archive"]["name"] == f"{folder}.zip", "unexpected archive name or version")
    require(report["archive"]["members"].get(f"{folder}/{executable}") == report["cli"],
            "archive inventory does not contain the measured executable")
    for item in (report["cli"], report["archive"], *report["archive"]["members"].values()):
        require(type(item["size"]) is int and item["size"] > 0
                and bool(re.fullmatch(r"[a-f0-9]{64}", item["sha256"])), "invalid artifact digest")


def compare_pair(a, b):
    sources = all(a[k] == b[k] for k in ("commit", "tree", "source_date_epoch"))
    comparable_cli = sources and a["build"] == b["build"]
    a_zip, b_zip = a["archive"], b["archive"]
    comparable_zip = comparable_cli and all(a_zip[k] == b_zip[k] for k in ("name", "python", "zlib"))
    old, new = a_zip["members"], b_zip["members"]
    cli_equal = a["cli"] == b["cli"]
    zip_equal = all(a_zip[k] == b_zip[k] for k in ("size", "sha256"))
    return {"variant": a["variant"], "cli_comparable": comparable_cli,
            "zip_comparable": comparable_zip, "cli_bytes_equal": cli_equal, "zip_bytes_equal": zip_equal,
            "reproducible": comparable_zip and cli_equal and zip_equal and old == new,
            "different_zip_members": [k for k in sorted(old.keys() | new.keys()) if old.get(k) != new.get(k)],
            "lanes": [a, b]}


def compare(args):
    version = getattr(args, "archive_version", "2.1.4-dev")
    artifact_prefix = "repro215" if version == "2.1.5-dev" else "repro214"
    groups = []
    for variant in args.variants:
        records = []
        for lane in ("a", "b"):
            suffix = f"-attempt-{args.attempt}" if args.attempt is not None else ""
            path = args.input / f"{artifact_prefix}-{variant}-{lane}{suffix}" / "report.json"
            try:
                require(path.stat().st_size <= 1024 * 1024, "evidence file too large")
                with path.open(encoding="utf-8") as file:
                    record = json.load(file)
                validate_record(record, variant, lane, args.commit, archive_version=version)
                records.append(record)
            except (ValueError, KeyError, TypeError, OSError) as err:
                groups.append({"variant": variant, "reproducible": False,
                               "incomplete_evidence": f"lane {lane}: {err}"})
                break
        else:
            groups.append(compare_pair(*records))
    successful = all(g["reproducible"] for g in groups)
    write_json(args.output, {"schema": 1, "profile": profile_for_archive(version), "commit": args.commit,
                            "all_supported_hosts": set(args.variants) == set(VARIANTS),
                            "reproducible": successful, "hosts": groups,
                            "scope": "Native DUR CLI and extracted development ZIP; no stable release certification."})
    for g in groups:
        print(f"{g['variant']}: {'match' if g['reproducible'] else 'NOT VERIFIED'}")
    return 0 if successful else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("pin", help="print the exact Rust release used by this experiment")
    b = sub.add_parser("build")
    b.add_argument("--variant", choices=VARIANTS, required=True)
    b.add_argument("--lane", choices=("a", "b"), required=True)
    b.add_argument("--commit")
    b.add_argument("--archive-version", choices=("2.1.4-dev", "2.1.5-dev"), default="2.1.4-dev")
    b.add_argument("--output", type=Path, required=True)
    c = sub.add_parser("compare")
    c.add_argument("--commit", required=True)
    c.add_argument("--archive-version", choices=("2.1.4-dev", "2.1.5-dev"), default="2.1.4-dev")
    c.add_argument("--input", type=Path, required=True)
    c.add_argument("--output", type=Path, required=True)
    c.add_argument("--attempt", type=int, help="match CI artifacts from this attempt only")
    c.add_argument("--variants", choices=VARIANTS, nargs="+", default=list(VARIANTS))
    args = parser.parse_args()
    try:
        if args.command == "pin":
            print(PIN)
        elif args.command == "build":
            build(args)
        else:
            require(bool(re.fullmatch(r"[a-f0-9]{40}", args.commit)), "invalid commit")
            require(len(set(args.variants)) == len(args.variants), "duplicate host variant")
            require(args.attempt is None or args.attempt > 0, "invalid CI attempt")
            return compare(args)
    except (ValueError, KeyError, TypeError, OSError, subprocess.SubprocessError) as err:
        print(f"repro214: {err}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
