#!/usr/bin/env python3
"""Build a native developer-preview installer only after installed-app smoke."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time

import studio_genesis_preview as p

NSIS = r'''
Unicode true
Name "DUR Studio Genesis 3.0 developer preview"
OutFile "pending.exe"
InstallDir "$LOCALAPPDATA\DURVEOX\DUR Studio Genesis Preview 3.0.0-dev"
RequestExecutionLevel user
Page directory
Page instfiles
Section
 IfFileExists "$INSTDIR\." refuse
 IfFileExists "$INSTDIR" refuse
 SetOverwrite off
 SetOutPath "$INSTDIR"
 File /r "payload\*.*"
 IfErrors fail
 SetErrorLevel 0
 Goto done
 refuse:
 SetErrorLevel 2
 Abort "Choose a new directory. Existing files are never replaced."
 fail:
 SetErrorLevel 3
 Abort "Installation did not complete."
 done:
SectionEnd
'''

def verify_source(archive, receipt, commit, variant):
    p.require(archive.is_file() and not archive.is_symlink() and receipt.is_file() and not receipt.is_symlink(),
              "ZIP and receipt must be regular files")
    r=json.loads(receipt.read_text(encoding="utf-8"))
    p.require(r.get("status")=="native_smoke_passed" and r.get("version")==p.VERSION and
              r.get("commit")==commit and r.get("platform")==variant and
              r.get("archive_sha256")==p.sha(archive) and r.get("archive_bytes")==archive.stat().st_size,
              "native archive receipt mismatch")
    hashes=r.get("compiler_sha256")
    p.require(isinstance(hashes,dict) and set(hashes)=={"dur","dur-genesis"} and
              all(isinstance(v,str) and len(v)==64 and all(c in "0123456789abcdef" for c in v) for v in hashes.values()),
              "invalid compiler digest")
    return [hashes["dur"],hashes["dur-genesis"]]

def payload_inventory(folder):
    # No links for Windows NSIS payload. Mac frameworks legitimately contain links
    # and are independently verified via codesign following a ditto copy.
    p.require(folder.is_dir() and not folder.is_symlink(),"installer directory missing or linked")
    result={}
    for file in folder.rglob("*"):
        p.require(not file.is_symlink(),"unexpected Windows installer payload link")
        if file.is_file():
            result[file.relative_to(folder).as_posix()]=p.sha(file)
        else:
            p.require(file.is_dir(),"unexpected installer payload type")
    return result

def windows(work,stage,installed,*,script=NSIS):
    tool=Path(os.environ["ProgramFiles(x86)"])/"NSIS"/"makensis.exe"
    p.require(tool.is_file(),"official runner NSIS is not installed")
    p.run([tool,"/VERSION"],capture_output=True)
    spec=work/"installer.nsi"
    spec.write_text(script,encoding="utf-8")
    payload=work/"payload"
    stage.rename(payload)
    expected=payload_inventory(payload)
    p.require(expected,"installer payload is empty")
    p.run([tool,"/V2",spec],cwd=work,timeout=300)
    artifact=work/"pending.exe"
    # The /D argument must be last, and NSIS requires it without quotes.
    # Python's argument quoting uses quotes for spaces; use a string command line
    # with a separately quoted executable and an unquoted /D= path as documented.
    command=subprocess.list2cmdline([str(artifact),"/S"])+" /D="+str(installed)
    subprocess.run(command,check=True,timeout=300)
    p.require(payload_inventory(installed)==expected,"installed file inventory differs from vetted payload")
    # Attempt to reinstall into existing directory must refuse and leave bytes unchanged.
    refusal=subprocess.run(command,timeout=300)
    p.require(refusal.returncode==2 and payload_inventory(installed)==expected,"installer overwrote or accepted existing directory")
    return artifact

def verify_dmg(artifact):
    # The native verifier sometimes races DiskImages service availability
    # immediately after hdiutil create. Retry ONLY its exact transient message.
    # An unverified or changed image can never be attached or published.
    p.require(artifact.is_file() and not artifact.is_symlink(),
              "native DMG verification requires a regular image")
    expected=p.sha(artifact)
    for attempt in range(3):
        p.require(p.sha(artifact)==expected,"DMG changed before verification")
        try:
            verified=p.run(["hdiutil","verify",artifact],timeout=180,capture_output=True)
        except subprocess.CalledProcessError as err:
            stderr=err.stderr or b""
            if isinstance(stderr,str):stderr=stderr.encode("utf-8")
            stdout=err.stdout or b""
            if isinstance(stdout,str):stdout=stdout.encode("utf-8")
            for output in (stdout,stderr):
                if output:print(output.decode("utf-8",errors="replace"),end="",flush=True)
            transient=(err.returncode==1 and
                       b"hdiutil: verify failed - Resource temporarily unavailable" in stderr.splitlines())
            if not transient or attempt==2:raise
            print(f"Native hdiutil verify transient resource unavailable; attempt {attempt+1}/3 failed, retrying same image.",flush=True)
            time.sleep(2**attempt)
            continue
        for output in (verified.stdout,verified.stderr):
            if output:print(output.decode("utf-8",errors="replace") if isinstance(output,bytes) else output,end="",flush=True)
        p.require(p.sha(artifact)==expected,"DMG changed during verification")
        return

def mac(work,stage,installed,*,volume="DUR Studio Genesis Preview"):
    artifact=work/"pending.dmg"
    # Preserve the bundle symlinks, flags and resource metadata via native tools.
    p.run(["hdiutil","create","-srcfolder",stage,"-volname",volume,
           "-format","UDZO",artifact],timeout=300)
    verify_dmg(artifact)
    mount=work/"mounted"
    mount.mkdir()
    p.run(["hdiutil","attach","-readonly","-nobrowse","-mountpoint",mount,artifact],timeout=180)
    try:
        # The image must contain the actual distributed bundle & companion examples.
        p.run(["ditto",mount,installed],timeout=180)
    finally:
        p.run(["hdiutil","detach",mount],timeout=120)
    return artifact

def build(variant,archive,receipt,commit,out):
    p.require(variant in p.PLATFORMS and p.SHA.fullmatch(commit),"invalid preview platform/commit")
    p.LEGACY.check_host(variant)
    hashes=verify_source(archive,receipt,commit,variant)
    win=variant=="Windows-x64"
    out.mkdir(parents=True,exist_ok=True)
    name=f"DUR-Studio-Genesis-{p.VERSION}-{variant}"+(".exe" if win else ".dmg")
    dest=out/name; record=out/(name+".json"); checksum=out/(name+".sha256")
    p.require(not any(os.path.lexists(x) for x in (dest,record,checksum)),"installer output already exists")
    # Working directory is system temp so existing smoke marker restrictions remain valid.
    with tempfile.TemporaryDirectory(prefix="dur-studio-installer-",ignore_cleanup_errors=True) as raw:
        work=Path(raw).resolve()
        source=work/"source";source.mkdir()
        if win:p.LEGACY.normal_windows_extract(archive,source)
        else:p.run(["ditto","-x","-k",archive,source],timeout=180)
        stage=source/p.DISPLAY
        installed=work/"installed"
        artifact=windows(work,stage,installed) if win else mac(work,stage,installed)
        p.smoke_folder(installed,variant,hashes,work)
        result={"status":"native_installed_app_smoke_passed","commit":commit,"version":p.VERSION,
                "platform":variant,"archive_sha256":p.sha(archive),"installer_sha256":p.sha(artifact),
                "installer_bytes":artifact.stat().st_size,"compiler_sha256":{"dur":hashes[0],"dur-genesis":hashes[1]},
                "scope":"developer preview only; no publisher signature or notarization; per-user extract/install"}
        # Cross-device /tmp and out may differ; stage complete files on destination.
        with tempfile.TemporaryDirectory(prefix=".installer-",dir=out) as pending:
            tmp=Path(pending)
            shutil.copyfile(artifact,tmp/dest.name)
            (tmp/record.name).write_text(json.dumps(result,sort_keys=True,indent=2)+"\n",encoding="utf-8")
            (tmp/checksum.name).write_text(f"{result['installer_sha256']}  {dest.name}\n",encoding="ascii")
            published=[]
            try:
                for d in (dest,record,checksum):
                    os.link(tmp/d.name,d);published.append(d)
            except OSError:
                for d in reversed(published):
                    if d.exists() and os.path.samefile(tmp/d.name,d):d.unlink()
                raise
    print(json.dumps(result,sort_keys=True))
    return dest

if __name__=="__main__":
    a=argparse.ArgumentParser(description=__doc__)
    a.add_argument("--platform",required=True,choices=p.PLATFORMS)
    a.add_argument("--archive",required=True,type=Path)
    a.add_argument("--receipt",required=True,type=Path)
    a.add_argument("--commit",required=True)
    a.add_argument("--out",required=True,type=Path)
    x=a.parse_args()
    try:build(x.platform,x.archive,x.receipt,x.commit,x.out)
    except (OSError,ValueError,RuntimeError,subprocess.SubprocessError) as err:a.exit(1,f"Installer: {err}\n")
