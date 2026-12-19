"""Bundle the tested native compiler CLI for the current host."""
import argparse
import os
from pathlib import Path
import shutil
import stat
import subprocess
import tempfile
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[2]
VERSION = "0.2.0-alpha.1"
VARIANTS = ("macOS-arm64", "macOS-x64", "Windows-x64", "Linux-x64")


def smoke(folder, binary):
    result = subprocess.run(
        [str(folder / binary), "run", str(folder / "ledger_batch.dur")],
        cwd=folder, capture_output=True, text=True, timeout=60, check=False,
    )
    if result.returncode or result.stdout.strip() != "910":
        raise RuntimeError(f"Native ledger smoke failed ({result.returncode}): {result.stdout}\n{result.stderr}")


def package(variant, binary):
    suffix = ".exe" if os.name == "nt" else ""
    basename = f"dur-next{suffix}"
    root_name = f"DUR-Next-{VERSION}-{variant}"
    output = ROOT / "dist-next" / f"{root_name}.zip"
    output.parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="dur-next-package-") as raw:
        temp = Path(raw).resolve()
        source = temp / "input"
        source.mkdir()
        shutil.copy2(binary, source / basename)
        shutil.copy2(ROOT / "examples/ledger_batch.dur", source / "ledger_batch.dur")
        shutil.copy2(ROOT / "LICENSE", source / "LICENSE.txt")
        shutil.copy2(ROOT / "docs/DUR-NEXT-RU.md", source / "START-HERE.md")
        with ZipFile(output, "w", ZIP_DEFLATED) as z:
            for p in sorted(source.iterdir()):
                z.write(p, f"{root_name}/{p.name}")
        # Exercise the actual archive; restore permissions as standard OS unzip tools do.
        extracted = temp / "extract"
        extracted.mkdir()
        with ZipFile(output) as z:
            if z.testzip() is not None:
                raise RuntimeError("archive integrity check failed")
            for entry in z.infolist():
                parts = Path(entry.filename).parts
                if len(parts) != 2 or parts[0] != root_name or parts[1] not in (
                    basename, "ledger_batch.dur", "LICENSE.txt", "START-HERE.md"
                ):
                    raise RuntimeError("unexpected archive entry")
                path = Path(z.extract(entry, extracted))
                if os.name != "nt":
                    path.chmod(stat.S_IMODE(entry.external_attr >> 16) & 0o777)
        smoke(extracted / root_name, basename)
    print(f"{output.name}: checked native run => 910")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("variant", choices=VARIANTS)
    parser.add_argument("binary", type=Path)
    args = parser.parse_args()
    package(args.variant, args.binary)
