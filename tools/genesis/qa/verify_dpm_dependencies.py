#!/usr/bin/env python3
"""Read-only Phase16 Cargo.lock, registry archive and extracted-source evidence."""
import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import tarfile
import tomllib

REGISTRY="registry+https://github.com/rust-lang/crates.io-index"
EXPECTED_NEW={
    ("sha2","0.10.9"),("cfg-if","1.0.5"),("cpufeatures","0.2.17"),
    ("libc","0.2.191"),("digest","0.10.7"),("block-buffer","0.10.4"),
    ("crypto-common","0.1.7"),("generic-array","0.14.7"),
    ("typenum","1.20.1"),("version_check","0.9.5"),
}


def require(ok, label):
    if not ok:
        raise ValueError(label)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def toml(p):
    return tomllib.loads(p.read_text(encoding="utf-8"))


def entries(p):
    lock=toml(p)
    require(lock["version"]==4,"lockfile version drift")
    result={(v["name"],v["version"]):v for v in lock["package"]}
    require(len(result)==len(lock["package"]),"ambiguous lock package key")
    return result


def verified_archive(cargo_home,p):
    stem=f'{p["name"]}-{p["version"]}'
    archives=list((cargo_home/"registry/cache").glob(f"*/{stem}.crate"))
    require(len(archives)==1,"missing/ambiguous archive: "+stem)
    archive=archives[0]
    raw=archive.read_bytes()
    require(p.get("source")==REGISTRY,"non-crates.io dependency: "+stem)
    require(sha(raw)==p["checksum"],"archive checksum mismatch: "+stem)
    src=cargo_home/"registry/src"/archive.parent.name/stem
    require(src.is_dir() and not src.is_symlink(),"missing/unsafe extracted source: "+stem)
    seen=set()
    expected_files=set()
    files=0
    licenses={}
    manifest=None
    with tarfile.open(archive,mode="r:gz") as t:
        for member in t:
            path=PurePosixPath(member.name)
            require(path.parts and path.parts[0]==stem and not path.is_absolute()
                    and ".." not in path.parts,"unsafe archive path: "+member.name)
            require(member.name not in seen,"duplicate archive path: "+member.name)
            seen.add(member.name)
            if member.isdir():
                continue
            require(member.isfile(),"non-regular archive member: "+member.name)
            rel=PurePosixPath(*path.parts[1:])
            require(rel.parts,"invalid root regular member")
            local=src.joinpath(*rel.parts)
            require(local.is_file() and all(not src.joinpath(*rel.parts[:n]).is_symlink()
                    for n in range(1,len(rel.parts)+1)),
                    "non-regular extracted file: "+str(local))
            payload=t.extractfile(member).read()
            require(local.read_bytes()==payload,"extracted file mismatch: "+str(local))
            files+=1
            expected_files.add(str(rel))
            if rel==PurePosixPath("Cargo.toml"):
                manifest=tomllib.loads(payload.decode("utf-8"))["package"]
            if len(rel.parts)==1 and rel.name.upper().startswith(("LICENSE","LICENCE","COPYING","NOTICE")):
                licenses[str(rel)]=sha(payload)
    local_files=set()
    for path in src.rglob("*"):
        require(not path.is_symlink() and (path.is_dir() or path.is_file()),
                "unsafe extracted entry: "+str(path))
        if path.is_file():
            local_files.add(path.relative_to(src).as_posix())
    require(local_files==expected_files | {".cargo-ok"},
            "unexpected/missing extracted registry files: "+stem)
    require(manifest is not None and
            (manifest["name"],manifest["version"])==(p["name"],p["version"]),
            "archive manifest identity mismatch")
    require(manifest.get("license") and licenses,"missing license evidence: "+stem)
    return {"name":p["name"],"version":p["version"],"source":p["source"],
            "checksum_sha256":p["checksum"],"archive_bytes":len(raw),
            "extracted_regular_files_verified":files,
            "license_declared":manifest["license"],"license_files_sha256":licenses,
            "dependencies":p.get("dependencies",[])}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo",required=True,type=Path)
    parser.add_argument("--baseline",required=True,type=Path)
    parser.add_argument("--cargo-home",required=True,type=Path)
    args=parser.parse_args()
    root,old,cargo=args.repo,args.baseline,args.cargo_home
    current,prior=entries(root/"Cargo.lock"),entries(old/"Cargo.lock")
    runtime=entries(root/"runtime/host/Cargo.lock")
    old_manifest,new_manifest=toml(old/"Cargo.toml"),toml(root/"Cargo.toml")
    require(old_manifest["dependencies"]=={"ethnum":"=1.5.3"},"unexpected baseline deps")
    require(new_manifest["dependencies"]=={"ethnum":"=1.5.3","sha2":"=0.10.9"},"unexpected new deps")
    require({k:v for k,v in old_manifest.items() if k!="dependencies"}==
            {k:v for k,v in new_manifest.items() if k!="dependencies"},"legacy manifest drift")
    require(set(prior)<=set(current) and set(current)-set(prior)==EXPECTED_NEW,
            "unexpected lock additions/deletions")
    package=("durc","0.1.0-alpha")
    require(current[package]["dependencies"]==["ethnum","sha2"],"unexpected lock root deps")
    require({k:v for k,v in prior[package].items() if k!="dependencies"}==
            {k:v for k,v in current[package].items() if k!="dependencies"},"root package identity drift")
    require(all(current[k]==v for k,v in prior.items() if k!=package),"legacy dependency pin drift")
    # Reachability exactly from sha2 through lock dependency edges; names
    # are unique in this closure (refuse ambiguous version choice).
    by_name={v["name"]:k for k,v in current.items()}
    require(len(by_name)==len(current),"ambiguous lock name in this profile")
    reached=set()
    todo=[("sha2","0.10.9")]
    while todo:
        key=todo.pop()
        if key in reached:
            continue
        reached.add(key)
        for dep in current[key].get("dependencies",[]):
            require(dep in by_name,"unresolved lock dependency: "+dep)
            todo.append(by_name[dep])
    require(reached==EXPECTED_NEW,"sha2 lock closure mismatch")
    runtime_hashes={}
    for rel in ("runtime/host/Cargo.toml","runtime/host/Cargo.lock"):
        data=(root/rel).read_bytes()
        require(data==(old/rel).read_bytes(),"runtime/host drift: "+rel)
        runtime_hashes[rel]=sha(data)
    dependencies=[]
    for key,p in sorted(current.items()):
        if key==package:
            continue
        require(runtime.get(key)==p,"root entry differs from existing runtime lock: "+str(key))
        record=verified_archive(cargo,p)
        record["new_in_phase16"]=key in reached
        record["matches_existing_runtime_lock_entry"]=True
        dependencies.append(record)
    print(json.dumps({"result":"passed","direct_pins":new_manifest["dependencies"],
        "new_sha2_closure_entries":len(reached),"registry_dependencies_total":len(dependencies),
        "legacy_root_entry_unchanged":True,"runtime_manifest_and_lock_sha256":runtime_hashes,
        "root_lock_sha256":sha((root/"Cargo.lock").read_bytes()),
        "extracted_files_verified":sum(d["extracted_regular_files_verified"] for d in dependencies),
        "dependencies":dependencies},sort_keys=True,indent=2))


if __name__=="__main__":
    main()
