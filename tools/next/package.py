"""Bundle DUR Next for this host and test the ZIP contents, not the staging files."""
import argparse
import os
from pathlib import Path
import platform
import stat
import subprocess
import sys
import tempfile
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[2]
VERSION = "1.3.0-alpha.1"
VARIANTS = ("macOS-arm64", "macOS-x64", "Windows-x64", "Linux-x64")


def host_variant():
    os_label = {"Darwin": "macOS", "Windows": "Windows", "Linux": "Linux"}.get(platform.system())
    arch = platform.machine().lower()
    arch_label = {"arm64": "arm64", "aarch64": "arm64", "amd64": "x64", "x86_64": "x64"}.get(arch)
    return f"{os_label}-{arch_label}"


def package(variant, binary):
    if host_variant() != variant:
        raise RuntimeError(f"refusing to label {host_variant()} binaries as {variant}")
    basename = "dur-next.exe" if os.name == "nt" else "dur-next"
    sources = {
        basename: binary.resolve(strict=True),
        "LICENSE.txt": ROOT / "LICENSE",
        "START-HERE.md": ROOT / "docs/START-HERE-1.3-RU.md",
        "DUR-1.3-RU.md": ROOT / "docs/DUR-1.3-RU.md",
        "DUR-BUILD3-RU.md": ROOT / "docs/DUR-BUILD3-RU.md",
        "block_receipt.dur": ROOT / "examples/block_receipt.dur",
        "inference_int.dur": ROOT / "examples/inference_int.dur",
        "ledger_batch.dur": ROOT / "examples/ledger_batch.dur",
        "project13.dur": ROOT / "examples/project13.dur",
        "smoke.py": ROOT / "tools/next/smoke.py",
        "smoke13.py": ROOT / "tools/next/smoke13.py",
        "host-Cargo.lock": ROOT / "runtime/host/Cargo.lock",
    }
    # Preserve the source tree: imports are resolved relative to the entry file directory.
    library = ROOT / "examples/lib13"
    if library.is_symlink() or not library.is_dir():
        raise ValueError(f"real module directory required: {library}")
    for path in sorted(library.rglob("*")):
        if path.is_symlink():
            raise ValueError(f"symlink not permitted in packaged modules: {path}")
        if path.is_file() and path.suffix == ".dur":
            sources[path.relative_to(ROOT / "examples").as_posix()] = path
    required_modules = {"lib13/math.dur", "lib13/samples.dur"}
    if not required_modules.issubset(sources):
        raise ValueError(f"missing release modules: {sorted(required_modules - sources.keys())}")
    for name, path in sources.items():
        if path.is_symlink() or not path.is_file() or path.stat().st_size == 0:
            raise ValueError(f"missing or invalid release input for {name}: {path}")
    folder_name = f"DUR-Next-{VERSION}-{variant}"
    output = ROOT / "dist-next" / f"{folder_name}.zip"
    output.parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="stage-", dir=output.parent) as raw:
        temp = Path(raw).resolve()
        pending = temp / output.name
        with ZipFile(pending, "w", ZIP_DEFLATED) as z:
            for name, path in sorted(sources.items()):
                entry = ZipInfo(f"{folder_name}/{name}", date_time=(1980, 1, 1, 0, 0, 0))
                entry.create_system = 3
                mode = 0o755 if name == basename else 0o644
                entry.external_attr = (stat.S_IFREG | mode) << 16
                entry.compress_type = ZIP_DEFLATED
                z.writestr(entry, path.read_bytes())

        # Verify exact membership and checksum, then test only extracted content.
        extract = temp / "extract"
        with ZipFile(pending) as z:
            expected = {f"{folder_name}/{name}" for name in sources}
            if set(z.namelist()) != expected or len(z.namelist()) != len(expected) or z.testzip():
                raise RuntimeError("archive inventory or integrity check failed")
            for entry in z.infolist():
                path = Path(z.extract(entry, extract))
                if os.name != "nt":
                    path.chmod(stat.S_IMODE(entry.external_attr >> 16) & 0o777)
        folder = extract / folder_name
        for smoke_test in ("smoke.py", "smoke13.py"):
            subprocess.run([sys.executable, str(folder / smoke_test)], cwd=folder, check=True, timeout=1200)
        # A new artifact only becomes visible once its own extracted CLI passed.
        os.replace(pending, output)
    print(f"Verified package: {output}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("variant", choices=VARIANTS)
    parser.add_argument("binary", type=Path)
    args = parser.parse_args()
    package(args.variant, args.binary)
