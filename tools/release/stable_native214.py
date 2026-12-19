#!/usr/bin/env python3
"""Build a test-only native stable-candidate ZIP and an honest host observation."""
import argparse
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import tempfile
from zipfile import BadZipFile
from zlib import error as ZlibError

import preflight214 as p
import repro214 as r
from stable_pipeline215 import VERSION_CHOICES, target

ROOT = Path(__file__).resolve().parents[2]
CHECKS = ("compiler-tests", "host-library-tests", "fresh-install", "extract-zip",
          "toolchain-free-check", "native-example-run", "legacy-bytecode-roundtrip")
PACKAGE = ("from pathlib import Path; import sys; "
           "sys.path.insert(0,sys.argv[1]); from package214 import package; "
           "package(sys.argv[2],Path(sys.argv[3]),Path(sys.argv[4]),version=sys.argv[5])")


def native_variant():
    machine = platform.machine().lower()
    if platform.system() == "Linux" and machine == "x86_64":
        return "Linux-x64"
    if platform.system() == "Darwin":
        return {"aarch64": "macOS-arm64", "arm64": "macOS-arm64", "x86_64": "macOS-x64"}.get(machine)
    if platform.system() == "Windows" and machine in ("amd64", "x86_64"):
        return "Windows-x64"
    return None


def source_identity(repo, commit, tree, *, version=p.VERSION):
    release = target(version)
    p.need(p.sha(commit, 40) and p.sha(tree, 40), "use exact 40-character commit and tree IDs")
    p.need(p.git(repo, "rev-parse", "HEAD").decode().strip() == commit
           and p.git(repo, "rev-parse", "HEAD^{tree}").decode().strip() == tree,
           "checkout is not the selected candidate commit and tree")
    try:
        frozen = p.blob(repo, commit, release.normative)
    except ValueError as err:
        raise ValueError(f"{release.normative}: frozen candidate rule inventory is required") from err
    normative = p.parse(frozen)
    p.fields(normative, ("schema", "version", "rules"), "normative inventory")
    p.need(type(normative["schema"]) is int and normative["schema"] == 1
           and normative["version"] == version and type(normative["rules"]) is dict
           and bool(normative["rules"]), "invalid frozen candidate rule inventory")
    p.need(not p.git(repo, "status", "--porcelain", "--untracked-files=no").strip(),
           "tracked candidate worktree is dirty")
    return {"repository": p.REPO, "version": version, "commit": commit, "tree": tree,
            "normative_sha256": p.digest(frozen)}


def build(args):
    repo = args.repo.resolve(strict=True)
    release = target(getattr(args, "version", p.VERSION))
    identity = source_identity(repo, args.commit, args.tree, version=release.version)
    p.need(native_variant() == args.variant, "expected this variant's native host")
    p.need(not os.path.lexists(args.output), "observation output directory must be new")
    rustc = Path(r.cmd(["rustup", "which", "--toolchain", r.PIN, "rustc"], capture=True))
    cargo = Path(r.cmd(["rustup", "which", "--toolchain", r.PIN, "cargo"], capture=True))
    rust_version = r.cmd([rustc, "-vV"], capture=True)
    p.need(rustc.parent == cargo.parent
           and f"release: {r.PIN}" in rust_version.splitlines()
           and f"host: {r.VARIANTS[args.variant]}" in rust_version.splitlines()
           and r.cmd([cargo, "-V"], capture=True).startswith(f"cargo {r.PIN} "),
           "wrong toolchain release or native Rust host")
    epoch = p.git(repo, "show", "-s", "--format=%ct", args.commit).decode().strip()
    with tempfile.TemporaryDirectory(prefix="dur214-stable-native-") as name:
        temp = Path(name).resolve()
        src = r.fresh_sources(temp, args.commit, export=lambda out, commit:
                              p.git(repo, "archive", "--format=zip", "--output", str(out), commit))
        env, build_target = r.build_env(temp, src, rustc.parent, epoch, args.variant)
        for key in tuple(env):
            if key.upper() in ("DUR_NET_ADDR", "DUR_STORAGE_ROOT"):
                del env[key]
        r.fetch_compiler_deps(cargo, src, env)
        r.cmd([cargo, "build", "--release", "--bin", "dur-next", "--bin", "dur",
               "--locked", "--offline"], src, env, capture=True)
        suffix = ".exe" if os.name == "nt" else ""
        compiler = build_target / "release" / ("dur-next" + suffix)
        vm = build_target / "release" / ("dur" + suffix)
        actual = r.cmd([compiler, "--version"], temp, env, capture=True)
        p.need(actual == release.compiler_version, "version is not the exact stable CLI; a preview cannot be relabeled")
        r.cmd([cargo, "fetch", "--manifest-path", "runtime/host/Cargo.toml", "--locked"], src,
              {**env, "CARGO_NET_OFFLINE": "false"}, capture=True)
        r.cmd([cargo, "test", "--locked", "--offline", "--all-targets"], src, env, capture=True)
        r.cmd([cargo, "test", "--manifest-path", "runtime/host/Cargo.toml", "--locked", "--offline",
               "--all-targets"], src, env, capture=True)
        package_env = {k: v for k, v in env.items() if k not in ("CARGO_TARGET_DIR", "CARGO_ENCODED_RUSTFLAGS")}
        r.cmd([sys.executable, "-B", "-c", PACKAGE, src / "tools/next", args.variant,
               compiler, vm, release.version], src, package_env, capture=True)
        archive_name = release.asset_name(args.variant)
        raw = p.read(src / "dist-next" / archive_name, p.MAX_ZIP)
        asset = release.inspect_zip(raw, args.variant)
        p.need(asset["cli"] == p.record_digest(p.read(compiler, 32 * 1024 * 1024)),
               "ZIP compiler differs from the exact clean-built compiler")
        vm_path = f"{archive_name[:-4]}/dur{suffix}"
        p.need(asset["members"][vm_path] == p.record_digest(p.read(vm, 32 * 1024 * 1024)),
               "ZIP VM differs from the exact clean-built VM")
        observation = {"schema": 1, "kind": "stable-native-host-observation", "candidate": identity,
                       "variant": args.variant, "host": r.VARIANTS[args.variant], "rustc": rust_version,
                       "compiler_version": actual, "checks": dict.fromkeys(CHECKS, True), "asset": asset,
                       "fresh_source_export": True, "fresh_build_directory": True,
                       "actions_provenance_attested": False, "publish_allowed": False}
        args.output.mkdir()
        with (args.output / archive_name).open("xb") as stream:
            stream.write(raw)
        r.write_json(args.output / "host-observation.json", observation)
        return observation


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=ROOT)
    parser.add_argument("--version", choices=VERSION_CHOICES, default=p.VERSION)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--tree", required=True)
    parser.add_argument("--variant", choices=tuple(r.VARIANTS), required=True)
    parser.add_argument("--output", type=Path, required=True)
    try:
        result = build(parser.parse_args())
        print(json.dumps(result, sort_keys=True))
        return 0
    except (ValueError, KeyError, TypeError, AttributeError, OSError, RuntimeError,
            BadZipFile, ZlibError, subprocess.SubprocessError) as err:
        print(json.dumps({"publish_allowed": False, "error": str(err)}, sort_keys=True))
        return 2


if __name__ == "__main__":
    sys.exit(main())
