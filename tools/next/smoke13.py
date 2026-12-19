"""Check the 1.3 CLI and compile and execute the shipped multi-file DUR project.

Usage: python smoke13.py [EXTRACTED_PACKAGE_DIRECTORY]
Requires Python 3, Rust/Cargo and the host dependencies; see the bundled guide.
No peer, filesystem capability or prebuilt example program is needed.
"""
import argparse
import os
from pathlib import Path
import re
import subprocess
import tempfile


VERSION = "DUR Next 1.3.0-alpha.1"


def run(args, cwd, env, *, want=None, error=None, timeout=60):
    p = subprocess.run([str(x) for x in args], cwd=cwd, env=env,
                       stdin=subprocess.DEVNULL, capture_output=True,
                       encoding="utf-8", errors="replace", timeout=timeout)
    if error is not None:
        ok = p.returncode > 0 and re.search(error, p.stderr, re.IGNORECASE)
    else:
        ok = p.returncode == 0 and (want is None or p.stdout.strip() == want)
    if not ok:
        raise RuntimeError(f"{args}: exit {p.returncode}; stdout={p.stdout!r}; stderr={p.stderr!r}")


def smoke(folder):
    folder = folder.resolve(strict=True)
    suffix = ".exe" if os.name == "nt" else ""
    cli = folder / ("dur-next" + suffix)
    project = folder / "project13.dur"
    for path in [cli, project, folder / "lib13/math.dur", folder / "lib13/samples.dur"]:
        if not path.is_file():
            raise RuntimeError(f"missing from package: {path}")
    clean = os.environ.copy()
    for key in ("DUR_STORAGE_ROOT", "DUR_NET_ADDR"):
        clean.pop(key, None)
    with tempfile.TemporaryDirectory(prefix="dur project 13 ") as work:
        tmp = Path(work)
        # A foreign cwd, containing a deliberately invalid lookalike module,
        # catches loaders that resolve relative to the process, not the entry.
        (tmp / "lib13").mkdir()
        (tmp / "lib13/math.dur").write_text("not a DUR module", encoding="utf-8")
        run([cli, "--version"], tmp, clean, want=VERSION)
        run([cli, "check", project], tmp, clean, want="OK")
        executable = tmp / ("calibration result" + suffix)
        run([cli, "build", project, executable], tmp, clean, timeout=900)
        run([executable], tmp, clean, want="-2500")

        def source(name, content):
            path = tmp / (name + ".dur")
            path.write_text(content + "\n", encoding="utf-8")
            return path

        mixed = source("implicit", "int main() { float64 a = 1; return float_to_int(a); }")
        run([cli, "check", mixed], tmp, clean, error=r"type mismatch")
        source("lib13/wrong", "module lib13.other; int f() { return 1; }")
        wrong = source("wrong", "import lib13.wrong; int main() { return f(); }")
        run([cli, "check", wrong], tmp, clean, error=r"does not match|mismatch")
        source("lib13/a", "module lib13.a; import lib13.b; int a() { return 1; }")
        source("lib13/b", "module lib13.b; import lib13.a; int b() { return 2; }")
        cycle = source("cycle", "import lib13.a; int main() { return a(); }")
        run([cli, "check", cycle], tmp, clean, error=r"cycle|cyclic")
        bounds = source("bounds", "int main() { IntVec v = vec_push(vec_new(), 9); return vec_get(v, 1); }")
        # Separate compilation and execution so a backend build failure cannot
        # masquerade as the expected runtime bounds failure.
        run([cli, "check", bounds], tmp, clean, want="OK")
        bad_exe = tmp / ("bounds" + suffix)
        run([cli, "build", bounds, bad_exe], tmp, clean, timeout=900)
        run([bad_exe], tmp, clean, error=r"bound|index|out of range")
    print("OK: packaged multi-file project -> native -2500; persistent IntVec; float64; "
          "signed BE wire format; implicit conversion, wrong module, cycle and index rejected")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, nargs="?", default=Path(__file__).resolve().parent)
    smoke(parser.parse_args().folder)
