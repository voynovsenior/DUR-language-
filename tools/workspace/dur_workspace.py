#!/usr/bin/env python3
"""DUR local source workspace v1. See docs/adr/0009-local-workspace-lock.md."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile
from zipfile import ZIP_STORED, ZipFile, ZipInfo

ID = re.compile(r"[a-z][a-z0-9_]{0,63}\Z")
VERSION = re.compile(r"(?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){2}\Z")
DEVICE = re.compile(r"(?:con|nul|aux|prn|com[0-9]|lpt[0-9])\Z")
MAX_FILES, MAX_BYTES = 64, 1024 * 1024
# Match Rust u8::is_ascii_whitespace(), which excludes vertical tab.
ASCII_SPACE = " \t\r\n\f"


def require(cond, message):
    if not cond:
        raise ValueError(message)


def object_pairs(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "duplicate JSON key: " + key)
        result[key] = value
    return result


def keys(obj, names, context):
    require(isinstance(obj, dict) and set(obj) == set(names.split()), "invalid fields in " + context)


def identifier(name):
    return isinstance(name, str) and ID.fullmatch(name) and not DEVICE.fullmatch(name)


def parts(value, source=False):
    require(isinstance(value, str) and len(value) <= 240, "invalid relative path")
    path = value.split("/")
    require(1 <= len(path) <= 12, "invalid path depth")
    if source:
        require(path[-1].endswith(".dur"), "expected .dur path")
        path[-1] = path[-1][:-4]
    require(all(identifier(s) for s in path), "nonportable relative path: " + repr(value))
    if source:
        require(path[0] != "vendor", "vendor is reserved")
        path[-1] += ".dur"
    return path


def node(path, directory=False):
    mode = path.lstat()
    require(not stat.S_ISLNK(mode.st_mode) and not (getattr(mode, "st_file_attributes", 0) & 0x400),
            "links/reparse points are not workspace inputs: " + str(path))
    require((stat.S_ISDIR if directory else stat.S_ISREG)(mode.st_mode), "unexpected file type: " + str(path))
    return mode


def directory(parent, components):
    for name in components:
        parent = parent / name
        node(parent, True)
    return parent


def read(path, limit):
    require(node(path).st_size <= limit, "file too large: " + str(path))
    with path.open("rb") as file:
        data = file.read(limit + 1)
    require(len(data) <= limit, "file too large: " + str(path))
    return data


def package_entry(data, name, version):
    fields = {}
    for line in data.decode("utf-8").split("\n"):
        line = line.strip(ASCII_SPACE)
        if not line or line.startswith("#"):
            continue
        key, sep, value = line.partition("=")
        key = key.strip(ASCII_SPACE)
        require(sep and key not in fields, "invalid/duplicate dur.project field in " + name)
        fields[key] = value.strip(ASCII_SPACE)
    keys(fields, "name version entry", name + "/dur.project")
    require(fields["name"] == name and fields["version"] == version, "package identity/version mismatch: " + name)
    require(len(parts(fields["entry"], True)) == 1, "entry must be local")
    return fields["entry"]


def digest(data):
    return hashlib.sha256(data).hexdigest()


def snapshot(root, *, portable=None):
    cfg = json.loads(read(root / "dur.workspace.json", 65536).decode("utf-8"), object_pairs_hook=object_pairs)
    keys(cfg, "format root packages", "dur.workspace.json")
    require(type(cfg["format"]) is int and cfg["format"] == 1, "unsupported workspace format")
    pkgs, app = cfg["packages"], cfg["root"]
    require(isinstance(pkgs, dict) and 1 <= len(pkgs) <= 64, "invalid package count")
    require(identifier(app) and app in pkgs, "unknown root package")
    records, staged, roots = {}, {}, []
    count = total = 0
    for name, pkg in sorted(pkgs.items()):
        require(identifier(name), "invalid package name: " + name)
        keys(pkg, "path version sources dependencies", name)
        path, version, srcs, deps = pkg["path"], pkg["version"], pkg["sources"], pkg["dependencies"]
        require(isinstance(version, str) and VERSION.fullmatch(version), "invalid exact version: " + name)
        path_parts = parts(path)
        require(not any(path_parts[:len(p)] == p or p[:len(path_parts)] == path_parts for p in roots),
                "overlapping package paths: " + path)
        roots.append(path_parts)
        folder = directory(root, path_parts)
        require(isinstance(srcs, list) and 1 <= len(srcs) <= MAX_FILES, "invalid source count: " + name)
        require(isinstance(deps, dict), "invalid dependencies for " + name)
        for dep, ver in deps.items():
            require(identifier(dep) and isinstance(ver, str) and VERSION.fullmatch(ver), "invalid dependency: " + dep)
        manifest = read(folder / "dur.project", 8192)
        entry = package_entry(manifest, name, version)
        require(entry in srcs, "entry missing from declared sources: " + name)
        if name == app:
            staged["dur.project"] = manifest
        if portable is not None:
            portable[path + "/dur.project"] = manifest
        hashes = {}
        for src in srcs:
            fs = parts(src, True)
            require(src not in hashes, "duplicate source: " + src)
            count += 1
            require(count <= MAX_FILES, "workspace source count exceeds 64")
            raw = read(directory(folder, fs[:-1]) / fs[-1], 65536)
            total += len(raw)
            require(total <= MAX_BYTES, "workspace sources exceed 1 MiB")
            raw.decode("utf-8")
            hashes[src] = digest(raw)
            target = src if name == app else "vendor/" + name + "/" + src
            staged[target] = raw
            if portable is not None:
                portable[path + "/" + src] = raw
        records[name] = dict(path=path, version=version, dependencies=deps, sources=hashes, manifest_sha256=digest(manifest))

    done, stack = set(), []
    def visit(name):
        require(name not in stack, "dependency cycle: " + " -> ".join(stack + [name]))
        if name in done:
            return
        stack.append(name)
        for dep, ver in sorted(records[name]["dependencies"].items()):
            require(dep in records and records[dep]["version"] == ver, "missing dependency or version conflict: " + name + " -> " + dep)
            visit(dep)
        stack.pop()
        done.add(name)
    visit(app)
    require(len(done) == len(records), "unreachable workspace packages: " + ", ".join(sorted(set(records) - done)))
    content = json.dumps(dict(format=1, root=app, packages=records), indent=2, sort_keys=True) + "\n"
    canonical_lock = content.encode("ascii")
    if portable is not None:
        packages = {name: {"path": row["path"], "version": row["version"],
                           "sources": sorted(row["sources"]), "dependencies": row["dependencies"]}
                    for name, row in records.items()}
        canonical_config = json.dumps({"format": 1, "root": app, "packages": packages},
                                      indent=2, sort_keys=True) + "\n"
        portable["dur.workspace.json"] = canonical_config.encode("ascii")
        portable["dur.lock"] = canonical_lock
    return canonical_lock, staged


def publish(path, data):
    try:
        node(path)
    except FileNotFoundError:
        pass
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".dur-lock-", delete=False) as out:
        temp = Path(out.name)
        try:
            out.write(data)
            out.close()
            os.replace(temp, path)
        finally:
            if temp.exists():
                temp.unlink()


def create_bundle(path, files):
    require(path.suffix.lower() == ".zip", "bundle path must end in .zip")
    require(not os.path.lexists(path), "bundle destination already exists")
    # Same-directory staging and no-clobber publication; do not silently
    # fall back to streaming or replacing existing files on other filesystems.
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".dur-bundle-", delete=False) as out:
        temp = Path(out.name)
        try:
            with ZipFile(out, "w", compression=ZIP_STORED, allowZip64=False) as bundle:
                for name, data in sorted(files.items()):
                    entry = ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
                    entry.create_system = 3
                    entry.external_attr = (stat.S_IFREG | 0o644) << 16
                    bundle.writestr(entry, data)
            out.flush()
            os.fsync(out.fileno())
            out.close()
            try:
                os.link(temp, path)
            except FileExistsError as err:
                raise ValueError("bundle destination already exists") from err
        finally:
            out.close()
            temp.unlink(missing_ok=True)


def cli(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    for name in ("lock", "verify", "check", "run", "build", "bundle"):
        cmd = sub.add_parser(name)
        cmd.add_argument("directory", type=Path)
        if name in ("build", "bundle"):
            cmd.add_argument("output", type=Path)
        if name in ("check", "run", "build"):
            cmd.add_argument("--compiler", default="dur-next")
    args = parser.parse_args(argv)
    node(args.directory, True)
    root = args.directory.resolve(strict=True)
    lock = root / "dur.lock"
    portable = {} if args.action == "bundle" else None
    expected, files = snapshot(root, portable=portable)
    if args.action == "lock":
        publish(lock, expected)
        print("locked")
        return 0
    require(read(lock, 2 * 1024 * 1024) == expected, "dur.lock is stale; review changes, then explicitly run lock")
    if args.action == "verify":
        print("verified")
        return 0
    if args.action == "bundle":
        create_bundle(args.output, portable)
        print("bundled")
        return 0
    exe = shutil.which(args.compiler)
    require(exe is not None, "compiler not found: " + args.compiler)
    with tempfile.TemporaryDirectory(prefix="dur-workspace-") as work:
        for rel, data in files.items():
            path = Path(work) / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("xb") as file:
                file.write(data)
        cmd = [os.path.abspath(exe), "package", args.action, work]
        if args.action == "build":
            cmd.append(str(args.output.absolute()))
        return subprocess.run(cmd, check=False).returncode


if __name__ == "__main__":
    try:
        sys.exit(cli())
    except (OSError, ValueError, RecursionError) as err:
        sys.exit("DUR workspace: " + str(err))
