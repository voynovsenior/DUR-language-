#!/usr/bin/env python3
"""Independent black-box checks for experimental dependency-free Genesis DPM."""
import argparse
import collections
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile

MANIFEST=b"DURPROJECT 1\nname alpha\nversion 0.1.0\nentry main.dur\n"
SOURCE=b"int main() { return 42; }\n"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def qualify(binary,reference=None,baseline_only=False):
    counts=collections.Counter()
    def check(ok,category,detail):
        if not ok: raise AssertionError(f"{category}: {detail}")
        counts[category]+=1
    with tempfile.TemporaryDirectory() as td:
        root=Path(td)
        def run(*args,exe=binary,deny=False):
            p=subprocess.run([exe,*args],cwd=root,capture_output=True,timeout=60)
            if (p.returncode!=0)!=deny or (deny and (p.stdout or not p.stderr)):
                raise AssertionError(f"{args}: {p.returncode} stdout={p.stdout[:400]!r} stderr={p.stderr[:500]!r}")
            return p.stdout
        def untouched(folder):
            return {p.name:p.read_bytes() for p in folder.iterdir() if p.is_file() and not p.is_symlink()}
        if baseline_only:
            missing=root/"alpha"
            run("new",missing,deny=True)
            check(not missing.exists(),"baseline","no project creation")
            run("project","lock",missing,deny=True)
            check(not missing.exists(),"baseline","no project lock")
            return counts
        p=root/"alpha"; q=root/"other"/"alpha"
        q.parent.mkdir()
        for folder in (p,q):
            run("new",folder)
            check(set(x.name for x in folder.iterdir())=={"dur.project","main.dur"},"new","exact starter inventory")
            check((folder/"dur.project").read_bytes()==MANIFEST and (folder/"main.dur").read_bytes()==SOURCE,
                  "new","exact starter content")
            before=untouched(folder)
            run("new",folder,deny=True)
            check(untouched(folder)==before,"new","existing project protected")
            for cmd in ("check","build","run"):
                run("project",cmd,folder,deny=True)
                check(untouched(folder)==before,"refusal","missing lock "+cmd)
            expected_ir=run("ir",folder/"main.dur")
            run("project","lock",folder)
            expected_lock=("DURLOCK 1\nmanifest "+sha(MANIFEST)+"\nsource "+sha(SOURCE)+"\nir "+sha(expected_ir)+"\n").encode()
            check((folder/"dur.lock").read_bytes()==expected_lock,"lock","exact SHA-256 lock")
            before=untouched(folder)
            run("project","lock",folder,deny=True)
            check(untouched(folder)==before,"lock","no overwrite")
            info=run("project","check",folder)
            check(info==b"OK project alpha 0.1.0 (DURIR 1 i64-checked; locked; no machine certification)\n",
                  "check","exact locked status")
            check(untouched(folder)==before,"check","read-only")
            result=json.loads(run("project","run",folder))
            direct=json.loads(run("run",folder/"main.dur"))
            check(result==direct and result["outcome"]=="returned" and result["value"]=="42","run","actual VM path")
            check(untouched(folder)==before,"run","no side effect")
            run("project","build",folder)
            check((folder/"project.durir").read_bytes()==expected_ir,"build","canonical IR output")
            exported=json.loads(run("run",folder/"project.durir"))
            check(exported==result,"build","real executable IR with matching VM")
            after=untouched(folder)
            run("project","build",folder,deny=True)
            check(untouched(folder)==after,"build","no overwrite")
        check((p/"dur.lock").read_bytes()==(q/"dur.lock").read_bytes(),"lock","different paths same snapshot")
        # Concurrent publishers must not overwrite one another or leave
        # partial files visible after all processes exit.
        race=root/"race"; run("new",race)
        for command,artifact in [("lock","dur.lock"),("build","project.durir")]:
            jobs=[subprocess.Popen([binary,"project",command,race],cwd=root,
                                   stdout=subprocess.PIPE,stderr=subprocess.PIPE) for _ in range(8)]
            results=[(job.communicate(timeout=30),job.returncode) for job in jobs]
            check(sum(rc==0 for _,rc in results)==1,"publication","exactly one "+command+" publisher")
            check(all(rc==0 or (not output[0] and bool(output[1])) for output,rc in results),
                  "publication","losing publishers refuse cleanly")
            check((race/artifact).is_file() and not any(x.name.startswith(".dur-pending-") for x in race.iterdir()),
                  "publication","complete artifact; no temp remains")
        # A nontrivial pure IR6 program uses actual project VM/build paths.
        fresh=root/"bitwise"
        run("new",fresh)
        custom=b"int helper(int a,int b){return ~(a^b);} int main(){return helper(7,3);}\n"
        (fresh/"main.dur").write_bytes(custom)
        raw=run("ir",fresh/"main.dur")
        check(raw.startswith(b"DURIR 6 "),"build","new IR6 profile")
        run("project","lock",fresh)
        run("project","build",fresh)
        check((fresh/"project.durir").read_bytes()==raw,"build","IR6 preserved")
        check(json.loads(run("project","run",fresh))["value"]=="-5","run","real IR6 result")
        # A non-default entry must be read exactly, not silently use main.dur.
        alternate=root/"alternate"; run("new",alternate)
        mpath=alternate/"dur.project"
        mpath.write_bytes(mpath.read_bytes().replace(b"entry main.dur",b"entry entry.dur"))
        entry=alternate/"entry.dur"
        entry.write_bytes(b"int main(){return 84/0;}\n")
        run("project","lock",alternate)
        trap=json.loads(run("project","run",alternate))
        check(trap==json.loads(run("run",entry)) and trap["outcome"]=="trapped" and
              trap["trap"]["kind"]=="division_by_zero","run","alternate entry / checked trap")
        run("project","build",alternate)
        check((alternate/"project.durir").read_bytes()==run("ir",entry),"build","alternate entry exact")
        # Tamper each hashed component; check, run, build fail without writes.
        (p/"project.durir").unlink()
        for file,replacement in [
            ("dur.project",MANIFEST.replace(b"0.1.0",b"0.1.1")),
            ("main.dur",SOURCE.replace(b"42",b"43")),
            ("dur.lock",expected_lock.replace(b"manifest ",b"other ")),
            ("dur.lock",expected_lock.replace(sha(expected_ir).encode(),b"0"*64)),
            ("dur.lock",expected_lock+b"extra\n"),
            ("main.dur",b"invalid source"),
        ]:
            path=p/file
            original=path.read_bytes(); path.write_bytes(replacement)
            before=untouched(p)
            for cmd in ("check","run","build"):
                run("project",cmd,p,deny=True)
                check(untouched(p)==before,"tamper",file+"/"+cmd)
            check(not (p/"project.durir").exists(),"tamper","no build publication")
            path.write_bytes(original)
        # Malformed manifest and invalid source cannot create a lock.
        for i,bad in enumerate([
            MANIFEST+b"dependency foreign 1.0.0\n",
            MANIFEST.replace(b"entry main.dur",b"entry ../main.dur"),
            MANIFEST.replace(b"entry main.dur",b"entry /main.dur"),
            MANIFEST.replace(b"entry main.dur",b"entry sub/main.dur"),
            MANIFEST.replace(b"entry main.dur",b"entry sub\\main.dur"),
            MANIFEST.replace(b"version 0.1.0",b"version 01.1.0"),
            MANIFEST.replace(b"version 0.1.0",b"version 1.2"),
            MANIFEST.replace(b"name alpha",b"name ALPHA"),
            MANIFEST.replace(b"entry main.dur",b"entry main.txt"),
            MANIFEST.replace(b"DURPROJECT 1",b"DURPROJECT 2"),
            MANIFEST+b"name extra\n",
            b"\xff",
        ]):
            folder=root/f"invalid{i}"; folder.mkdir()
            (folder/"dur.project").write_bytes(bad); (folder/"main.dur").write_bytes(SOURCE)
            before=untouched(folder)
            run("project","lock",folder,deny=True)
            check(untouched(folder)==before,"refusal","manifest "+str(i))
        invalid=root/"badsource"; run("new",invalid)
        (invalid/"main.dur").write_bytes(b"int main(){return 1 + ;}")
        before=untouched(invalid)
        run("project","lock",invalid,deny=True)
        check(untouched(invalid)==before,"refusal","invalid source")
        # Existing destination and symlink handling: no read/write through a
        # symlink intentionally inserted in a trusted temporary directory.
        target=root/"external"
        for file in ("dur.project","main.dur"):
            folder=root/("linked-"+file.replace(".","-")); run("new",folder)
            original=(folder/file).read_bytes()
            target.write_bytes(original)
            (folder/file).unlink()
            (folder/file).symlink_to(target)
            run("project","lock",folder,deny=True)
            check(target.read_bytes()==original and not (folder/"dur.lock").exists(),"symlink",file)
        folder=root/"linked-dur-lock"; run("new",folder); run("project","lock",folder)
        original=(folder/"dur.lock").read_bytes()
        target.write_bytes(original)
        (folder/"dur.lock").unlink(); (folder/"dur.lock").symlink_to(target)
        for cmd in ("lock","check","run","build"):
            run("project",cmd,folder,deny=True)
            check(target.read_bytes()==original and (folder/"dur.lock").is_symlink() and
                  not (folder/"project.durir").exists(),"symlink","valid lock/"+cmd)
        folder=root/"linked-project-durir"; run("new",folder); run("project","lock",folder)
        target.write_bytes(b"do not touch")
        (folder/"project.durir").symlink_to(target)
        run("project","build",folder,deny=True)
        check(target.read_bytes()==b"do not touch" and (folder/"project.durir").is_symlink(),"symlink","artifact")
        link=root/"linked-root"; link.symlink_to(p,target_is_directory=True)
        for alias in (link,str(link)+"/",str(link)+"/."):
            for cmd in ("check","run","build"):
                before=untouched(p)
                run("project",cmd,alias,deny=True)
                check(untouched(p)==before,"symlink","project root/"+cmd)
        for cmd in ("check","run","build"):
            before=untouched(p)
            run("project",cmd,str(p)+"/../alpha",deny=True)
            check(untouched(p)==before,"refusal","parent component/"+cmd)
        # Illegal slug and existing non-project path do not get replaced.
        for name in ("Bad","space name","bad.name","a"*65,"con","nul","com1","com0","lpt0"):
            folder=root/name
            run("new",folder,deny=True)
            check(not folder.exists(),"new","invalid slug "+name)
        occupied=root/"occupied"; occupied.write_bytes(b"keep")
        run("new",occupied,deny=True)
        check(occupied.read_bytes()==b"keep","new","existing file")
        if reference:
            for body in ["return 6*7;","return 84/2;","return ~0;"]:
                src=root/"old.dur"; src.write_text("int main(){"+body+"}")
                for args in [("ir",src),("run",src),("convert",src,"--to","c"),("convert",src,"--to","rust"),("convert",src,"--to","python")]:
                    check(run(*args)==run(*args,exe=reference),"legacy",str(args))
    return counts

def qualify_resolver(script):
    """Independent CLI checks for the separate metadata-only offline resolver."""
    counts=collections.Counter()
    def check(ok,label):
        if not ok: raise AssertionError("offline resolver: "+label)
        counts["offline_resolver"]+=1
    with tempfile.TemporaryDirectory() as td:
        root=Path(td); registry=root/"registry"
        def run(*cmd,deny=False):
            p=subprocess.run([sys.executable,script,*cmd],cwd=root,capture_output=True,timeout=60)
            if (p.returncode!=0)!=deny or (deny and (p.stdout or not p.stderr)):
                raise AssertionError(f"{cmd}: {p.returncode} {p.stdout[:400]!r} {p.stderr[:500]!r}")
            return p.stdout
        def snapshot():
            return {p.relative_to(registry):p.read_bytes() for p in registry.rglob("*") if p.is_file()}
        pin=run("seed-demo",registry).decode().strip()
        req=registry/"requirements.json"; idx=registry/"index.json"
        def pin_of(data): return "sha256:"+sha(data)
        check(pin==pin_of(idx.read_bytes()),"index pin exact")
        original= snapshot()
        args=[registry,"--requirements",req,"--index",idx,"--index-pin",pin]
        lock=root/"lock.json"; second=root/"second.json"
        digest=run("resolve",*args,"--out",lock).decode().strip()
        check(digest==pin_of(lock.read_bytes()),"envelope hash")
        report=json.loads(lock.read_bytes())
        check(report["requirements_pin"]==pin_of(req.read_bytes()) and report["index_pin"]==pin,"bound inputs")
        check(report["workspace"]["packages"]["library"]["version"]=="1.0.0","backtracking lower selected")
        check(report["workspace"]["packages"]["support"]["version"]=="1.0.0","shared range respected")
        check(run("verify",*args,"--lock",lock).decode().strip()==digest,"verify exact")
        run("resolve",*args,"--out",second)
        check(second.read_bytes()==lock.read_bytes(),"deterministic bytes")
        run("resolve",*args,"--out",lock,deny=True)
        check(snapshot()==original and pin_of(lock.read_bytes())==digest,"no source/dependency mutation")
        # Independent changed constraints: allowing support 2 forces the
        # resolver to choose the higher library version rather than hardcode demo.
        config=json.loads(req.read_bytes()); config["dependencies"]["support"]="^2.0.0"
        req.write_text(json.dumps(config,separators=(",",":")))
        third=root/"higher.json"
        run("resolve",*args,"--out",third)
        chosen=json.loads(third.read_bytes())["workspace"]["packages"]
        check(chosen["library"]["version"]=="1.1.0" and chosen["support"]["version"]=="2.0.0","different graph selected")
        run("verify",*args,"--lock",lock,deny=True)
        check(pin_of(lock.read_bytes())==digest,"stale envelope refused unchanged")
        # Impossible range fails before publication.
        config["dependencies"]["library"]=">=1.1.0 <2.0.0"; config["dependencies"]["support"]="^1.0.0"
        req.write_text(json.dumps(config,separators=(",",":")))
        denied=root/"impossible.json"
        run("resolve",*args,"--out",denied,deny=True)
        check(not denied.exists(),"unsatisfiable graph refused")
    return counts

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("genesis",type=Path); p.add_argument("--reference",type=Path)
    p.add_argument("--baseline-only",action="store_true")
    p.add_argument("--resolver",type=Path)
    a=p.parse_args()
    if not a.baseline_only and not a.reference: p.error("--reference required")
    counts=qualify(a.genesis.resolve(strict=True),a.reference.resolve(strict=True) if a.reference else None,a.baseline_only)
    if a.resolver and not a.baseline_only:
        counts.update(qualify_resolver(a.resolver.resolve(strict=True)))
    print(json.dumps({"result":"passed","checks":counts,"total":sum(counts.values()),"scope":"dependency-free local DPM exact snapshots; no registry"},sort_keys=True))
