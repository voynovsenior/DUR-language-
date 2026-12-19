"""Verify the development gate, or build and smoke-test this host's 1.4.1-dev ZIP."""

import argparse
import json
import os
from pathlib import Path
import platform
import stat
import subprocess
import sys
import tempfile
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[2]
VERSION = "1.4.1-dev"
VARIANTS = ("macOS-arm64", "macOS-x64", "Windows-x64", "Linux-x64")
PROJECT = "examples/readiness14"
PROJECT_OUTPUT = "141"


def host_variant():
    os_label = {"Darwin": "macOS", "Windows": "Windows", "Linux": "Linux"}.get(platform.system())
    arch_label = {"arm64": "arm64", "aarch64": "arm64", "amd64": "x64",
                  "x86_64": "x64"}.get(platform.machine().lower())
    return f"{os_label}-{arch_label}"


def run(args, cwd, env=None, *, timeout=60):
    return subprocess.run([str(x) for x in args], cwd=cwd, env=env,
                          stdin=subprocess.DEVNULL, capture_output=True,
                          encoding="utf-8", errors="replace", timeout=timeout)


def check(args, cwd, env, want, *, timeout=60):
    result = run(args, cwd, env, timeout=timeout)
    if result.returncode or result.stdout.rstrip("\n") != want:
        raise RuntimeError(f"{args}: exit {result.returncode}; "
                           f"stdout={result.stdout!r}; stderr={result.stderr!r}")


def verify_gate():
    gate = [sys.executable, ROOT / "tools/release/stability.py", "--json", "--require-stable"]
    result = run(gate, ROOT)
    if result.returncode not in (0, 1):
        raise RuntimeError(f"invalid readiness evidence: exit {result.returncode}; "
                           f"stdout={result.stdout!r}; stderr={result.stderr!r}")
    report = json.loads(result.stdout)
    if not isinstance(report, dict) or report.get("valid") is not True:
        raise RuntimeError("invalid readiness evidence report")
    stable = report.get("stable")
    if type(stable) is not bool or stable != (result.returncode == 0):
        raise RuntimeError("readiness gate exit status contradicts its report")
    print(result.stdout, end="")
    print(f"Strict readiness gate returned {result.returncode}; development CI may continue.")


def smoke(folder, binary, work):
    cli = folder / binary
    project = folder / PROJECT
    clean_env = {key: value for key, value in os.environ.items()
                 if key.upper() not in {"DUR_STORAGE_ROOT", "DUR_NET_ADDR"}}
    check([cli, "--version"], work, clean_env, f"DUR Next {VERSION}")
    check([cli, "package", "check", project], work, clean_env, "OK")
    check([cli, "package", "run", project], work, clean_env, PROJECT_OUTPUT, timeout=600)
    source = folder / "examples/ownership141.dur"
    check([cli, "check", source], work, clean_env, "OK", timeout=600)
    check([cli, "run", source], work, clean_env, "142", timeout=600)
    # Backward compatibility: compile and execute a shipped pre-package program.
    check([cli, "run", folder / "examples/inference_int.dur"], work, clean_env,
          "11", timeout=180)


def package(variant, binary):
    if host_variant() != variant:
        raise ValueError(f"refusing to label {host_variant()} binaries as {variant}")
    executable = "dur-next.exe" if os.name == "nt" else "dur-next"
    sources = {
        executable: binary,
        "LICENSE.txt": ROOT / "LICENSE",
        "DUR-1.4.1-READINESS-RU.md": ROOT / "docs/DUR-1.4.1-READINESS-RU.md",
        "examples/ownership141.dur": ROOT / "examples/ownership141.dur",
        "examples/inference_int.dur": ROOT / "examples/inference_int.dur",
        **{f"{PROJECT}/{path}": ROOT / PROJECT / path
           for path in ("dur.project", "main.dur", "lib/format.dur")},
    }
    for name, path in sources.items():
        if path.is_symlink() or not path.is_file() or path.stat().st_size == 0:
            raise ValueError(f"invalid artifact input for {name}: {path}")
    folder_name = f"DUR-Next-{VERSION}-{variant}"
    output = ROOT / "dist-next" / f"{folder_name}.zip"
    output.parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="stage14-", dir=output.parent) as temp:
        stage = Path(temp).resolve()
        pending = stage / output.name
        with ZipFile(pending, "w", ZIP_DEFLATED) as z:
            for name, path in sorted(sources.items()):
                entry = ZipInfo(f"{folder_name}/{name}", date_time=(1980, 1, 1, 0, 0, 0))
                entry.create_system = 3
                mode = 0o755 if name == executable else 0o644
                entry.external_attr = (stat.S_IFREG | mode) << 16
                entry.compress_type = ZIP_DEFLATED
                z.writestr(entry, path.read_bytes())

        extract = stage / "extract"
        with ZipFile(pending) as z:
            expected = {f"{folder_name}/{name}" for name in sources}
            entries = z.namelist()
            if len(entries) != len(expected) or set(entries) != expected or z.testzip():
                raise RuntimeError("artifact inventory or integrity check failed")
            for entry in z.infolist():
                path = Path(z.extract(entry, extract))
                if os.name != "nt":
                    path.chmod(stat.S_IMODE(entry.external_attr >> 16))

        # Prove the packaged sources resolve outside the source checkout/ZIP root.
        work = stage / "foreign cwd"
        work.mkdir()
        smoke(extract / folder_name, executable, work)
        os.replace(pending, output)

    print(f"Verified development-only artifact: {output}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("verify-gate")
    bundle = sub.add_parser("package")
    bundle.add_argument("variant", choices=VARIANTS)
    bundle.add_argument("binary", type=Path)
    args = parser.parse_args()
    if args.command == "verify-gate":
        verify_gate()
    else:
        package(args.variant, args.binary)
