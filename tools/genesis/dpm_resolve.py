#!/usr/bin/env python3
"""Offline, metadata-only Genesis dependency adapter for legacy DUR workspaces.

Never fetch registry data, execute dependencies, invoke a compiler, or modify
the source workspace. The dependency envelope is distinct from a Genesis
scalar project's compiler lock. Only explicit outputs are created.
"""
import argparse
import json
import os
from pathlib import Path
import sys
import tempfile

WORKSPACE_TOOLS = Path(__file__).resolve().parents[1] / "workspace"
sys.path.insert(0, str(WORKSPACE_TOOLS))
from dur_resolve import resolve
from dur_workspace import (canonical, check_pin, node, object_pairs, pin_bytes,
                           read, require, snapshot, source_object)

FORMAT = "dur-genesis-offline-dependencies/1"
MAX_LOCK = 4 * 1024 * 1024


def envelope(root, requirements, index, index_pin):
    """Reuse the pinned resolver and graph validator on exact manifest snapshots."""
    root = root.absolute()
    node(root, True)
    check_pin(index_pin, "offline index")
    raw_requirements = read(requirements, 65536)
    raw_index = read(index, 1024 * 1024)
    require(pin_bytes(raw_index) == index_pin, "offline index pin mismatch")
    # New private metadata copies ensure the pin describes the exact bytes
    # consumed by the resolver (rather than a later read of a mutable path).
    with tempfile.TemporaryDirectory(prefix="genesis-dpm-") as tmp:
        folder = Path(tmp)
        req, idx = folder / "requirements.json", folder / "index.json"
        req.write_bytes(raw_requirements)
        idx.write_bytes(raw_index)
        configuration = resolve(root, req, idx, index_pin)

    # snapshot checks actual pinned source objects, source bytes, exact
    # versions, and complete graph. It returns staged bytes, never executes.
    lock, _staged = snapshot(root, configuration=configuration)
    result = canonical({
        "format": FORMAT,
        "requirements_pin": pin_bytes(raw_requirements),
        "index_pin": index_pin,
        "workspace": configuration,
        "workspace_lock": json.loads(lock, object_pairs_hook=object_pairs),
        "workspace_lock_pin": pin_bytes(lock),
    })
    require(len(result) <= MAX_LOCK, "dependency envelope exceeds limit")
    return result


def publish_new(path, data):
    """Atomic no-clobber publication in an existing output directory."""
    node(path.parent, True)
    require(not os.path.lexists(path), "output already exists")
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".genesis-dpm-",
                                     delete=False) as out:
        temporary = Path(out.name)
        try:
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
            out.close()
            # Hard links fail closed if unsupported; never replace an output.
            os.link(temporary, path)
        finally:
            out.close()
            temporary.unlink(missing_ok=True)


def seed_demo(root):
    """Write a real small local registry, source cache, app and requirements."""
    # Complete a new directory only. Never reuse or touch an existing root.
    root.mkdir(exist_ok=False)
    (root / "app").mkdir()
    (root / ".dur-cache").mkdir()

    def put(path, data):
        with path.open("xb") as out:
            out.write(data)

    def manifest(name, version):
        return f"name={name}\nversion={version}\nentry=main.dur\n".encode("ascii")

    put(root / "app/dur.project", manifest("app", "1.0.0"))
    put(root / "app/main.dur", b"module app scoped;import vendor.library.main;int main(){return vendor.library.main.value();}\n")

    def package(name, version, deps, value):
        raw = source_object(name, version, deps, manifest(name, version), {
            "main.dur": f"module vendor.{name}.main;pub int value(){{return {value};}}\n".encode("ascii"),
        })
        pin = pin_bytes(raw)
        put(root / ".dur-cache" / (pin.removeprefix("sha256:") + ".json"), raw)
        return pin

    old = package("library", "1.0.0", {"support": "1.0.0"}, 42)
    new = package("library", "1.1.0", {"support": "2.0.0"}, 43)
    support = package("support", "1.0.0", {}, 5)
    incompatible = package("support", "2.0.0", {}, 6)
    index = canonical({
        "format": "dur-offline-index/1",
        "packages": {"library": {"1.0.0": old, "1.1.0": new},
                     "support": {"1.0.0": support, "2.0.0": incompatible}},
    })
    put(root / "index.json", index)
    pin = pin_bytes(index)
    put(root / "index.pin", (pin + "\n").encode("ascii"))
    put(root / "requirements.json", canonical({
        "format": "dur-requirements/1",
        "root": "app",
        "version": "1.0.0",
        "path": "app",
        "sources": ["main.dur"],
        "dependencies": {"library": "^1.0.0", "support": "^1.0.0"},
    }))
    return pin


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    sub = cli.add_subparsers(dest="action", required=True)
    seed = sub.add_parser("seed-demo", help="create a fresh local example folder")
    seed.add_argument("root", type=Path)
    for name in ("resolve", "verify"):
        command = sub.add_parser(name)
        command.add_argument("root", type=Path)
        command.add_argument("--requirements", type=Path, required=True)
        command.add_argument("--index", type=Path, required=True)
        command.add_argument("--index-pin", required=True)
        command.add_argument("--out" if name == "resolve" else "--lock",
                             type=Path, required=True)
    args = cli.parse_args(argv)
    try:
        if args.action == "seed-demo":
            print(seed_demo(args.root))
            return 0
        data = envelope(args.root, args.requirements, args.index, args.index_pin)
        if args.action == "resolve":
            publish_new(args.out, data)
        else:
            require(read(args.lock, MAX_LOCK) == data,
                    "dependency envelope differs from fresh pinned resolution")
        print(pin_bytes(data))
        return 0
    except (OSError, ValueError, TypeError, KeyError, RecursionError) as err:
        print(f"Genesis DPM: {err}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
