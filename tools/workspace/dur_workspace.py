#!/usr/bin/env python3
"""DUR local and content-pinned source workspaces. See ADR 0009 and ADR 0060."""
import argparse
import base64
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


PIN = re.compile(r"sha256:([a-f0-9]{64})\Z")
CACHE = ".dur-cache"
MAX_OBJECT = 2 * 1024 * 1024


def canonical(obj):
    return (json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True) + "\n").encode("ascii")


def external_package(root, name, version, pin):
    match = PIN.fullmatch(pin) if isinstance(pin, str) else None
    require(match, "expected exact lowercase SHA-256 pin: " + name)
    filename = match[1] + ".json"
    raw = read(directory(root, [CACHE]) / filename, MAX_OBJECT)
    require(digest(raw) == match[1], "source pin mismatch: " + name)
    obj = json.loads(raw.decode("ascii"), object_pairs_hook=object_pairs)
    keys(obj, "format name version dependencies manifest sources", "external source object")
    require(obj["format"] == "dur-source-v1" and obj["name"] == name and obj["version"] == version,
            "external package identity/version mismatch: " + name)
    require(isinstance(obj["sources"], dict) and 1 <= len(obj["sources"]) <= MAX_FILES,
            "invalid external source inventory")
    require(canonical(obj) == raw, "noncanonical external source object")
    return obj, filename, raw


def decode_member(encoded, limit):
    require(isinstance(encoded, str) and len(encoded) <= (limit + 2) // 3 * 4,
            "invalid/oversize external source member")
    data = base64.b64decode(encoded, validate=True)
    require(len(data) <= limit and base64.b64encode(data).decode("ascii") == encoded,
            "noncanonical/oversize external source member")
    return data


def source_object(name, version, deps, manifest, sources):
    def b64(data):
        return base64.b64encode(data).decode("ascii")
    return canonical(dict(format="dur-source-v1", name=name, version=version, dependencies=deps,
                          manifest=b64(manifest), sources={path: b64(data) for path, data in sources.items()}))


def snapshot(root, *, portable=None, export_name=None, exported=None):
    cfg = json.loads(read(root / "dur.workspace.json", 65536).decode("utf-8"), object_pairs_hook=object_pairs)
    keys(cfg, "format root packages", "dur.workspace.json")
    fmt = cfg["format"]
    require(type(fmt) is int and fmt in (1, 2), "unsupported workspace format")
    pkgs, app = cfg["packages"], cfg["root"]
    require(isinstance(pkgs, dict) and 1 <= len(pkgs) <= 64, "invalid package count")
    require(identifier(app) and app in pkgs, "unknown root package")
    if export_name is not None:
        require(identifier(export_name) and export_name in pkgs, "unknown package to export")
    records, staged, roots = {}, {}, []
    count = total = 0
    for name, pkg in sorted(pkgs.items()):
        require(identifier(name), "invalid package name: " + name)
        pinned = fmt == 2 and isinstance(pkg, dict) and "pin" in pkg
        keys(pkg, "pin version" if pinned else "path version sources dependencies", name)
        version = pkg["version"]
        require(isinstance(version, str) and VERSION.fullmatch(version), "invalid exact version: " + name)
        if pinned:
            require(name != app, "workspace root must be local")
            obj, filename, raw_obj = external_package(root, name, version, pkg["pin"])
            srcs, deps = sorted(obj["sources"]), obj["dependencies"]
            manifest = decode_member(obj["manifest"], 8192)
            location = {"pin": pkg["pin"]}
            if portable is not None:
                portable[CACHE + "/" + filename] = raw_obj
        else:
            path, srcs, deps = pkg["path"], pkg["sources"], pkg["dependencies"]
            path_parts = parts(path)
            require(not any(path_parts[:len(p)] == p or p[:len(path_parts)] == path_parts for p in roots),
                    "overlapping package paths: " + path)
            roots.append(path_parts)
            folder = directory(root, path_parts)
            manifest = read(folder / "dur.project", 8192)
            location = {"path": path}
            if portable is not None:
                portable[path + "/dur.project"] = manifest
        require(isinstance(srcs, list) and 1 <= len(srcs) <= MAX_FILES, "invalid source count: " + name)
        require(isinstance(deps, dict) and len(deps) <= 64, "invalid dependencies for " + name)
        for dep, ver in deps.items():
            require(identifier(dep) and isinstance(ver, str) and VERSION.fullmatch(ver), "invalid dependency: " + dep)
        entry = package_entry(manifest, name, version)
        require(entry in srcs, "entry missing from declared sources: " + name)
        if name == app:
            staged["dur.project"] = manifest
        hashes, export_files = {}, {}
        for src in srcs:
            fs = parts(src, True)
            require(src not in hashes, "duplicate source: " + src)
            count += 1
            require(count <= MAX_FILES, "workspace source count exceeds 64")
            raw = (decode_member(obj["sources"][src], 65536) if pinned
                   else read(directory(folder, fs[:-1]) / fs[-1], 65536))
            total += len(raw)
            require(total <= MAX_BYTES, "workspace sources exceed 1 MiB")
            raw.decode("utf-8")
            hashes[src] = digest(raw)
            target = src if name == app else "vendor/" + name + "/" + src
            staged[target] = raw
            if portable is not None and not pinned:
                portable[path + "/" + src] = raw
            if name == export_name:
                export_files[src] = raw
        records[name] = dict(version=version, dependencies=deps, sources=hashes, manifest_sha256=digest(manifest), **location)
        if name == export_name:
            exported.append(source_object(name, version, deps, manifest, export_files))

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
    content = json.dumps(dict(format=fmt, root=app, packages=records), indent=2, sort_keys=True) + "\n"
    canonical_lock = content.encode("ascii")
    require(len(canonical_lock) <= MAX_OBJECT, "workspace lock exceeds 2 MiB")
    if portable is not None:
        packages = {name: ({"pin": row["pin"], "version": row["version"]} if "pin" in row else
                           {"path": row["path"], "version": row["version"],
                           "sources": sorted(row["sources"]), "dependencies": row["dependencies"]})
                    for name, row in records.items()}
        canonical_config = json.dumps({"format": fmt, "root": app, "packages": packages},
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


def publish_object(cache_dir, data):
    node(cache_dir, True)
    hexdigest = digest(data)
    path = cache_dir / (hexdigest + ".json")
    # Same-directory no-clobber publication, including under concurrent exporters.
    with tempfile.NamedTemporaryFile(dir=cache_dir, prefix=".dur-object-", delete=False) as out:
        temp = Path(out.name)
        try:
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
            out.close()
            try:
                os.link(temp, path)
            except FileExistsError:
                require(read(path, MAX_OBJECT) == data, "existing cache object differs")
        finally:
            out.close()
            temp.unlink(missing_ok=True)
    return "sha256:" + hexdigest


def cli(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    for name in ("lock", "verify", "check", "run", "build", "bundle", "cache-package"):
        cmd = sub.add_parser(name)
        cmd.add_argument("directory", type=Path)
        if name == "cache-package":
            cmd.add_argument("name")
            cmd.add_argument("cache_directory", type=Path)
        if name in ("build", "bundle"):
            cmd.add_argument("output", type=Path)
        if name in ("check", "run", "build"):
            cmd.add_argument("--compiler", default="dur-next")
    args = parser.parse_args(argv)
    node(args.directory, True)
    root = args.directory.resolve(strict=True)
    lock = root / "dur.lock"
    portable = {} if args.action == "bundle" else None
    exported = []
    expected, files = snapshot(root, portable=portable, export_name=getattr(args, "name", None), exported=exported)
    if args.action == "lock":
        publish(lock, expected)
        print("locked")
        return 0
    require(read(lock, 2 * 1024 * 1024) == expected, "dur.lock is stale; review changes, then explicitly run lock")
    if args.action == "cache-package":
        print(publish_object(args.cache_directory, exported[0]))
        return 0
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
