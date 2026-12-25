#!/usr/bin/env python3
"""Native CLI developer preview; old Genesis ZIP contract is unchanged."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile

import studio_genesis_preview as p
import studio_native_installer as native
sys.path.insert(0,str(p.ROOT/"tools/genesis"))
import verify_package as unix_zip
import verify_package_windows as win_zip

CLI_NSIS=native.NSIS.replace("DUR Studio Genesis 3.0 developer preview","DUR Genesis CLI 3.0 developer preview").replace(
    "DUR Studio Genesis Preview 3.0.0-dev","DUR Genesis CLI Preview 3.0.0-dev")

def verified_zip(archive,checksum,commit,variant):
    p.require(not archive.is_symlink() and checksum.is_file() and not checksum.is_symlink(),"regular ZIP/checksum required")
    before=p.sha(archive)
    if variant=="Windows-x64":data=win_zip.inspect(archive,commit,checksum)
    else:data=unix_zip.inspect(archive,variant,commit,checksum)
    p.require(p.sha(archive)==before,"ZIP changed during validation")
    return data,before

def write_payload(stage,data,legacy,variant,commit,zip_sha):
    win=variant=="Windows-x64"
    suffix=".exe" if win else ""
    genesis_name="bin/dur-genesis"+suffix
    legacy_name="bin/dur"+suffix
    entries=dict(data)
    p.require(genesis_name in entries and legacy_name not in entries and
              "INSTALLER-MANIFEST.json" not in entries and "CLI-START-HERE.txt" not in entries,"wrong payload inventory")
    p.header(legacy,variant)
    entries[legacy_name]=legacy.read_bytes()
    p.require(entries[legacy_name]!=entries[genesis_name],"legacy and Genesis must be distinct binaries")
    entries["CLI-START-HERE.txt"]=(
        "DURVEOX | DUR Genesis CLI developer preview\n"
        "Use bin/dur and bin/dur-genesis (Windows: .exe) from a terminal.\n"
        "This is not stable; no publisher signature or notarization.\n"
        "Installer does not modify PATH or replace an existing build.\n"
        "Remove only the installed preview directory to uninstall.\n"
    ).encode()
    manifest={"schema":"dur-genesis-cli-installer-v1","version":p.VERSION,"platform":variant,"commit":commit,
              "archive_sha256":zip_sha,"files":{name:hashlib.sha256(raw).hexdigest() for name,raw in entries.items()}}
    entries["INSTALLER-MANIFEST.json"]=(json.dumps(manifest,sort_keys=True,indent=2)+"\n").encode()
    stage.mkdir()
    for name,raw in entries.items():
        dest=stage/name
        # The verified ZIP whitelist is authoritative; still ensure no escape.
        p.require(dest.resolve().is_relative_to(stage.resolve()) and not dest.exists(),"unsafe/duplicate installer path")
        dest.parent.mkdir(parents=True,exist_ok=True)
        dest.write_bytes(raw)
        dest.chmod(0o755 if name in (genesis_name,legacy_name) else 0o644)
    return native.payload_inventory(stage)

def installed_smoke(installed,variant,expected,work):
    p.require(native.payload_inventory(installed)==expected,"installed file inventory mismatch")
    suffix=".exe" if variant=="Windows-x64" else ""
    legacy=installed/("bin/dur"+suffix); genesis=installed/("bin/dur-genesis"+suffix)
    for binary in (legacy,genesis):
        p.header(binary,variant)
        if variant=="macOS-arm64":
            p.run(["codesign","--verify","--strict",binary])
    # Existing smoke uses installed legacy check/build/run, then actual
    # installed Genesis legacy IR, typed IR8 and locked-package operations.
    p.compiler_smoke(legacy,genesis,work)
    p.require(native.payload_inventory(installed)==expected,"installed compiler smoke modified distribution")
    return {"dur":p.sha(legacy),"dur-genesis":p.sha(genesis)}

def build(variant,archive,checksum,legacy,commit,out):
    p.require(variant in p.PLATFORMS and p.SHA.fullmatch(commit),"invalid preview platform/commit")
    p.LEGACY.check_host(variant)
    p.require(legacy.is_file() and not legacy.is_symlink(),"trusted locally built legacy binary required")
    data,zip_sha=verified_zip(archive,checksum,commit,variant)
    out.mkdir(parents=True,exist_ok=True)
    name=f"DUR-Genesis-CLI-{p.VERSION}-{variant}"+(".exe" if variant=="Windows-x64" else ".dmg")
    dest=out/name; receipt=out/(name+".json"); sidecar=out/(name+".sha256")
    p.require(not any(os.path.lexists(f) for f in (dest,receipt,sidecar)),"installer output already exists")
    with tempfile.TemporaryDirectory(prefix="dur-cli-installer-",ignore_cleanup_errors=True) as raw:
        work=Path(raw).resolve();stage=work/"stage";installed=work/"installed"
        expected=write_payload(stage,data,legacy,variant,commit,zip_sha)
        if variant=="Windows-x64":artifact=native.windows(work,stage,installed,script=CLI_NSIS)
        else:artifact=native.mac(work,stage,installed,volume="DUR Genesis CLI Preview")
        hashes=installed_smoke(installed,variant,expected,work)
        record={"status":"native_installed_cli_smoke_passed","version":p.VERSION,"commit":commit,"platform":variant,
                "archive_sha256":zip_sha,"compiler_sha256":hashes,"installer_sha256":p.sha(artifact),
                "installer_bytes":artifact.stat().st_size,"installed_regular_files":len(expected),
                "scope":"developer preview only; no publisher signature or notarization; per-user install/copy"}
        with tempfile.TemporaryDirectory(prefix=".cli-installer-",dir=out) as raw_pending:
            pending=Path(raw_pending)
            shutil.copyfile(artifact,pending/dest.name)
            p.require(p.sha(pending/dest.name)==record["installer_sha256"],"installer changed during staging")
            (pending/receipt.name).write_text(json.dumps(record,sort_keys=True,indent=2)+"\n",encoding="utf-8")
            (pending/sidecar.name).write_text(f"{record['installer_sha256']}  {dest.name}\n",encoding="ascii")
            published=[]
            try:
                for file in (dest,receipt,sidecar):
                    os.link(pending/file.name,file);published.append(file)
            except OSError:
                for file in reversed(published):
                    if file.exists() and os.path.samefile(file,pending/file.name):file.unlink()
                raise
    print(json.dumps(record,sort_keys=True))
    return dest

if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--platform",required=True,choices=p.PLATFORMS)
    ap.add_argument("--archive",required=True,type=Path)
    ap.add_argument("--checksum",required=True,type=Path)
    ap.add_argument("--legacy",required=True,type=Path)
    ap.add_argument("--commit",required=True)
    ap.add_argument("--out",required=True,type=Path)
    a=ap.parse_args()
    try:build(a.platform,a.archive,a.checksum,a.legacy,a.commit,a.out)
    except (OSError,ValueError,RuntimeError,subprocess.SubprocessError) as err:ap.exit(1,f"CLI installer: {err}\n")
