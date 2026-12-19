"""Assemble & smoke-test DUR Studio using its native Electron distribution. Stdlib only."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import plistlib
import shutil
import stat
import subprocess
import sys
import tempfile
import urllib.request
import zipfile

VERSION = "0.1.0-alpha.1"
ELECTRON = "45.8.2"
# Pinned to the official electron/electron v45.8.2 release asset digests.
# See https://github.com/electron/electron/releases/tag/v45.8.2 .
RUNTIMES = {
    "macOS-arm64": ("darwin-arm64", "4b70082b29acbb746d1a0d4f20290ca7f988f2c07a29a2082b2b3b88bac79b1e", "aarch64-apple-darwin"),
    "macOS-x64": ("darwin-x64", "5f24b6b10fdc4c40ca1ff4927cc4f7f29a3743f63230a4970d10c282f5b8ab2f", "x86_64-apple-darwin"),
    "Windows-x64": ("win32-x64", "995589212d0daceb6e37e828dcc565765c343aba9bf2b7acbc4f912c8b1be3b3", "x86_64-pc-windows-msvc"),
}
ROOT = Path(__file__).resolve().parents[2]
STARTER = "int main() {\n    int answer = 6 * 7;\n    return answer;\n}\n"
DISPLAY = "DUR Studio"


def sha256(path):
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def official_runtime(variant, temp):
    arch, digest, _ = RUNTIMES[variant]
    filename = f"electron-v{ELECTRON}-{arch}.zip"
    target = temp / filename
    url = f"https://github.com/electron/electron/releases/download/v{ELECTRON}/{filename}"
    req = urllib.request.Request(url, headers={"User-Agent": f"DUR-Studio-packager/{VERSION}"})
    with urllib.request.urlopen(req, timeout=120) as reader, target.open("wb") as writer:
        shutil.copyfileobj(reader, writer)
    if sha256(target) != digest:
        raise ValueError(f"Incorrect Electron checksum: {filename}. Refusing to package it.")
    return target


def check_host(variant):
    wanted_os = "Windows" if variant.startswith("Windows") else "Darwin"
    want_arm = variant.endswith("arm64")
    machine = platform.machine().lower()
    if platform.system() != wanted_os or machine not in (("arm64", "aarch64") if want_arm else ("amd64", "x86_64")):
        raise RuntimeError(f"{variant} requires a matching native build host; got {platform.system()} {machine}.")


def app_and_resources(folder, win):
    if win:
        return folder / "DUR Studio.exe", folder / "resources"
    bundle = folder / "DUR Studio.app" / "Contents"
    return bundle / "MacOS" / DISPLAY, bundle / "Resources"


def inject_studio(resources, compiler, win):
    src = ROOT / "studio"
    manifest = json.loads((src / "package.json").read_text(encoding="utf-8"))
    main = (src / manifest["main"]).resolve()
    if not main.is_relative_to(src.resolve()) or not main.is_file():
        raise ValueError("Missing or invalid studio/package.json main entry")
    app_dir = resources / "app"
    if app_dir.exists() or (resources / "app.asar").exists():
        raise ValueError("Unexpected pre-installed Electron app")
    (resources / "default_app.asar").unlink(missing_ok=True)
    for entry in src.rglob("*"):
        if entry.is_symlink():
            raise ValueError(f"Studio input must not contain symlinks: {entry}")
    shutil.copytree(src, app_dir, ignore=shutil.ignore_patterns(".*", "node_modules", "__pycache__", "test", "tests", "*.log"))
    dest = resources / "compiler"
    dest.mkdir()
    embedded = dest / ("dur.exe" if win else "dur")
    shutil.copy2(compiler, embedded)
    if not win:
        embedded.chmod(0o755)
    return embedded


def docs_and_example(folder, win):
    shutil.copyfile(ROOT / "LICENSE", folder / "DUR-LICENSE.txt")
    third = folder / "third-party"
    third.mkdir(exist_ok=True)
    (folder / "example").mkdir()
    (folder / "example" / "hello.dur").write_text(STARTER, encoding="utf-8")
    app = "DUR Studio.exe" if win else "DUR Studio.app"
    (folder / "START-HERE.txt").write_text(
        f"DUR Studio {VERSION}\n\n"
        f"Распакуйте ZIP полностью, затем откройте {app}. "
        "Не переносите EXE отдельно от папок поставки.\n"
        "Откройте example/hello.dur и нажмите Run: результат — 42. "
        "Редактор работает без интернета. Встроенный dur компилирует поддерживаемое "
        "подмножество DUR в байт-код. Отдельная установка Rust или Node.js не нужна.\n\n"
        "Это экспериментальная сборка. Она не подписана сертификатом разработчика; "
        "macOS-версия не нотарифицирована Apple, в Windows у DUR Studio нет собственной подписи издателя. "
        "Если политика компьютера блокирует запуск, не отключайте защиту.\n\n"
        "DUR: see DUR-LICENSE.txt. Electron and Chromium notices are included in this archive.\n",
        encoding="utf-8")


def mac_bundle(runtime_zip, stage, tmp):
    raw = tmp / "electron"
    raw.mkdir()
    subprocess.run(["ditto", "-x", "-k", str(runtime_zip), str(raw)], check=True)
    bundle = stage / f"{DISPLAY}.app"
    shutil.move(str(raw / "Electron.app"), bundle)
    for license_name in ("LICENSE", "LICENSES.chromium.html"):
        shutil.copy2(raw / license_name, stage / "third-party" / license_name)
    info = bundle / "Contents" / "Info.plist"
    with info.open("rb") as f:
        plist = plistlib.load(f)
    (bundle / "Contents" / "MacOS" / plist["CFBundleExecutable"]).rename(bundle / "Contents" / "MacOS" / DISPLAY)
    plist.update(CFBundleExecutable=DISPLAY, CFBundleName=DISPLAY, CFBundleDisplayName=DISPLAY,
                 CFBundleIdentifier="dev.durlang.studio", CFBundleShortVersionString="0.1.0",
                 CFBundleVersion="1", NSHumanReadableCopyright="DUR Studio contributors; see bundled notices.")
    with info.open("wb") as f:
        plistlib.dump(plist, f)
    return bundle



def mac_signing_order(bundle, embedded):
    """Select code objects, not symlinks or nested apps' main executables."""
    def inside_out(root):
        if not root.is_dir():
            return
        for child in sorted(root.iterdir()):
            if child.is_symlink():
                continue
            if child.is_dir():
                if child.suffix == ".framework":
                    versions = child / "Versions"
                    if versions.is_dir():
                        current = versions / "Current"
                        if (not current.is_symlink() or
                                current.resolve().parent != versions.resolve() or
                                not current.is_dir()):
                            raise ValueError(f"Broken framework Current symlink: {current}")
                        for version in sorted(versions.iterdir()):
                            if version.is_dir() and not version.is_symlink():
                                yield from inside_out(version)
                                yield version
                    else:
                        yield from inside_out(child)
                        yield child
                else:
                    yield from inside_out(child)
                    if child.suffix in (".app", ".xpc", ".appex", ".bundle"):
                        yield child
            elif (child.suffix in (".dylib", ".so", ".node")
                  or child.name in ("app_shim_loader", "chrome_crashpad_handler")):
                yield child

    yield embedded
    yield from inside_out(bundle / "Contents" / "Frameworks")
    yield bundle


def mac_sign(bundle, embedded):
    # Apple TN2206: sign nested code inside-out, including framework versions.
    # Only use --deep for verification, never for signing. Re-seal the shipped
    # Electron framework and helpers as well as DUR after changing the bundle.
    for target in mac_signing_order(bundle, embedded):
        print(f"Signing {target.name} ({target.relative_to(bundle)})", flush=True)
        subprocess.run(["codesign", "--force", "--sign", "-", str(target)], check=True)
    subprocess.run(["codesign", "--verify", "--deep", "--strict", "--verbose=2", str(bundle)], check=True)


def normal_windows_extract(archive, dest):
    # For verified upstream releases, and for our own freshly-produced archive.
    with zipfile.ZipFile(archive) as z:
        for member in z.infolist():
            name = member.filename
            parts = name.replace("\\", "/").split("/")
            if name.startswith(("/", "\\")) or ":" in name or ".." in parts:
                raise ValueError("Unsafe member path in ZIP")
            if stat.S_ISLNK(member.external_attr >> 16):
                raise ValueError("Unexpected symlink in Windows ZIP")
        z.extractall(dest)


def zip_windows(stage, out):
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for p in sorted(stage.rglob("*")):
            if p.is_file():
                z.write(p, p.relative_to(stage.parent))


def compiler_smoke(compiler, temp):
    program = temp / "hello.dur"
    bytecode = temp / "hello.durb"
    program.write_text(STARTER, encoding="utf-8")
    subprocess.run([str(compiler), "check", str(program)], check=True, timeout=20)
    subprocess.run([str(compiler), "build", str(program), str(bytecode)], check=True, timeout=20)
    result = subprocess.run([str(compiler), "run", str(bytecode)], capture_output=True,
                            check=True, timeout=20, text=True)
    if result.stdout.strip() != "42":
        raise RuntimeError(f"Compiler smoke failed: {result.stdout!r}")
    print("Bundled compiler: check + build + run => 42", flush=True)


def read_smoke_log(file):
    if not file.is_file():
        return ""
    with file.open("rb") as details:
        details.seek(max(0, file.stat().st_size - 32768))
        return details.read(32768).decode("utf-8", errors="replace")


def smoke_zip(artifact, win):
    # Exercise the *extracted ZIP*, not files left over from the build.
    with tempfile.TemporaryDirectory(prefix="dur-ide-smoke-", ignore_cleanup_errors=True) as raw:
        temp = Path(raw).resolve()
        if win:
            normal_windows_extract(artifact, temp)
        else:
            subprocess.run(["ditto", "-x", "-k", str(artifact), str(temp)], check=True)
        folder = temp / DISPLAY
        binary, resources = app_and_resources(folder, win)
        compiler = resources / "compiler" / ("dur.exe" if win else "dur")
        if not (resources / "app" / "package.json").is_file() or not (folder / "START-HERE.txt").is_file():
            raise RuntimeError("Missing packaged app or quick start.")
        if not win:
            subprocess.run(["codesign", "--verify", "--deep", "--strict", str(folder / f"{DISPLAY}.app")], check=True)
        compiler_smoke(compiler, temp)
        marker = temp / "ui.result"
        logfile = temp / "electron.log"
        env = os.environ.copy()
        env.pop("DUR_COMPILER_PATH", None)
        env.pop("ELECTRON_RUN_AS_NODE", None)
        env["DUR_STUDIO_SMOKE_RESULT"] = str(marker)
        env["ELECTRON_ENABLE_LOGGING"] = "1"
        env["ELECTRON_LOG_FILE"] = str(logfile)
        # Will start the normal BrowserWindow. The app smoke presses Run on the starter
        # and verifies the visible console output before writing 'ok' and exiting.
        argv = [str(binary), f"--user-data-dir={temp / 'profile'}",
                "--enable-logging=file", f"--log-file={logfile}", "--dur-studio-smoke"]
        try:
            result = subprocess.run(argv, cwd=folder, env=env, timeout=120)
            failure = f"exit code {result.returncode}" if result.returncode else ""
        except subprocess.TimeoutExpired:
            failure = "window test exceeded 120 seconds"
        note = read_smoke_log(marker).strip()
        if failure or note != "ok":
            print(f"UI smoke status: {failure or 'unconfirmed'}; marker: {note or '(none)'}", flush=True)
            print(f"Electron log (tail): {read_smoke_log(logfile) or '(none)'}", flush=True)
            raise RuntimeError("The packaged IDE did not confirm the end-to-end UI test.")
        print("Extracted desktop app: renderer Run => 42", flush=True)


def build(variant, out_dir):
    check_host(variant)
    win = variant.startswith("Windows")
    _, _, target_triple = RUNTIMES[variant]
    compiler = ROOT / "target" / target_triple / "release" / ("dur.exe" if win else "dur")
    if not compiler.is_file():
        raise RuntimeError(f"Build the Rust dur binary for {target_triple} first")
    out_dir.mkdir(parents=True, exist_ok=True)
    artifact = out_dir.resolve() / f"DUR-Studio-{VERSION}-{variant}.zip"
    with tempfile.TemporaryDirectory(prefix="dur-ide-pack-") as raw:
        tmp = Path(raw)
        stage = tmp / DISPLAY
        stage.mkdir()
        runtime = official_runtime(variant, tmp)
        if win:
            normal_windows_extract(runtime, stage)
            (stage / "electron.exe").rename(stage / "DUR Studio.exe")
        docs_and_example(stage, win)
        if not win:
            bundle = mac_bundle(runtime, stage, tmp)
        _, resources = app_and_resources(stage, win)
        embedded = inject_studio(resources, compiler, win)
        if win:
            zip_windows(stage, artifact)
        else:
            # Ad-hoc signing preserves integrity after replacing the upstream
            # application resources. This is *not* Developer ID or notarization.
            mac_sign(bundle, embedded)
            subprocess.run(["ditto", "-c", "-k", "--sequesterRsrc", "--keepParent", str(stage), str(artifact)], check=True)
    smoke_zip(artifact, win)
    print(f"{artifact.name} {artifact.stat().st_size} bytes SHA-256 {sha256(artifact)}", flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("variant", choices=RUNTIMES)
    p.add_argument("--out", type=Path, default=ROOT / "dist-studio")
    args = p.parse_args()
    build(args.variant, args.out)
