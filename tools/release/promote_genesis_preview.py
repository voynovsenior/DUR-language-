#!/usr/bin/env python3
"""Fail-closed promotion of exact native Genesis CI assets to a prerelease.

Only executes in the dedicated release branch GitHub Actions context.
No token is read by tests; there is no local publishing path.
"""
from __future__ import annotations

import hashlib
import http.client
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import tempfile
import urllib.error
import urllib.parse
import urllib.request
import zipfile

REPO="voynovsenior/DUR-language-"
BRANCH="release/dur-genesis-preview"
VERSION="3.0.0-dev"
HEX=re.compile(r"[a-f0-9]{64}")
COMMIT=re.compile(r"[a-f0-9]{40}")
PLATFORMS=("macOS-arm64","Windows-x64")
ARTIFACT_MAX=512*1024*1024
MEMBER_MAX=512*1024*1024
JSON_MAX=1024*1024
PROVIDERS=("2.1.5-provider-aarch64.yml","2.1.5-provider-macos-arm64.yml","2.1.5-provider-macos-x64.yml",
           "2.1.5-provider-msvc-x64.yml","2.1.5-provider-native-arm64.yml")

def require(ok,message):
    if not ok:raise ValueError(message)

def sha(path):
    with path.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()

def unique_object(items):
    result={}
    for k,v in items:
        require(k not in result,"duplicate JSON key")
        result[k]=v
    return result

def json_bytes(raw):
    require(len(raw)<=JSON_MAX,"oversized JSON")
    return json.loads(raw,object_pairs_hook=unique_object)

def id_value(x):return type(x) is int and x>0
def hash_value(x):return isinstance(x,str) and HEX.fullmatch(x) is not None

def required_workflows(phase):
    return {"frontend.yml",f"genesis-phase{phase}.yml","genesis-studio-preview.yml","genesis-cli-installer.yml",*PROVIDERS}

def artifact_specs():
    specs={}
    for platform in PLATFORMS:
        specs[f"genesis-cli-installer-preview-{platform}"]=("genesis-cli-installer.yml",platform,"cli")
        specs[f"genesis-studio-preview-{platform}"]=("genesis-studio-preview.yml",platform,"studio-zip")
        specs[f"genesis-studio-installer-preview-{platform}"]=("genesis-studio-preview.yml",platform,"studio-installer")
    return specs

def validate_plan(plan):
    require(isinstance(plan,dict) and set(plan)=={"phase","target_sha","gates","artifacts"},"invalid promotion plan")
    phase=plan["phase"]
    require(type(phase) is int and 50<=phase<=999 and isinstance(plan["target_sha"],str) and COMMIT.fullmatch(plan["target_sha"]),"invalid phase or SHA")
    for field,want in (("gates",required_workflows(phase)),("artifacts",set(artifact_specs()))):
        records=plan[field]
        require(isinstance(records,dict) and set(records)==want and all(id_value(x) for x in records.values()) and len(set(records.values()))==len(records),"missing/duplicate gate or artifact ID")
    return plan

def validate_run(meta,plan,workflow):
    require(meta.get("id")==plan["gates"][workflow] and meta.get("head_sha")==plan["target_sha"] and
            meta.get("head_branch")==f"dev/dur-3.0-genesis-phase{plan['phase']}" and
            meta.get("path")==".github/workflows/"+workflow and meta.get("status")=="completed" and meta.get("conclusion")=="success" and
            meta.get("repository",{}).get("full_name")==REPO,"CI run is not exact successful qualified workflow")

def validate_jobs(jobs):
    require(isinstance(jobs,dict) and type(jobs.get("total_count")) is int and jobs["total_count"]>0 and
            jobs["total_count"]==len(jobs.get("jobs",[])) and all(j.get("status")=="completed" and j.get("conclusion")=="success" for j in jobs["jobs"]),
            "missing, unsuccessful, skipped or paginated gate jobs")

def validate_artifact(meta,plan,name):
    workflow,_,_=artifact_specs()[name]
    run=meta.get("workflow_run") or {}
    digest=meta.get("digest")
    require(meta.get("id")==plan["artifacts"][name] and meta.get("name")==name and meta.get("expired") is False and
            run.get("id")==plan["gates"][workflow] and run.get("head_sha")==plan["target_sha"] and
            run.get("head_branch")==f"dev/dur-3.0-genesis-phase{plan['phase']}" and
            type(meta.get("size_in_bytes")) is int and 0<meta["size_in_bytes"]<=ARTIFACT_MAX and
            isinstance(digest,str) and digest.startswith("sha256:") and hash_value(digest[7:]),"artifact identity or digest mismatch")
    return digest[7:]

def expected_names(platform,kind):
    stem=f"DUR-Studio-Genesis-{VERSION}-{platform}"
    cli=f"DUR-Genesis-{VERSION}-{platform}"
    extension=".dmg" if platform=="macOS-arm64" else ".exe"
    installer=(f"DUR-Genesis-CLI-{VERSION}-{platform}" if kind=="cli" else stem)+extension
    if kind=="studio-zip":return {stem+".zip",stem+".zip.sha256",stem+".json"}
    if kind=="studio-installer":return {installer,installer+".sha256",installer+".json"}
    return {installer,installer+".sha256",installer+".json",cli+".zip",cli+".zip.sha256"}

def extract_outer(archive,out,platform,kind):
    expected=expected_names(platform,kind)
    seen=set()
    with zipfile.ZipFile(archive) as z:
        for info in z.infolist():
            name=PurePosixPath(info.filename)
            require(info.orig_filename==info.filename and not name.is_absolute() and "\\" not in info.filename and info.filename in (str(name),str(name)+"/") and
                    all(x not in (".","..") for x in info.filename.split("/")),"unsafe artifact path")
            if info.is_dir():
                # GitHub upload-artifact may include explicit top-level directories.
                require(kind=="cli" and info.filename in ("dist-cli-installers/","dist-cli-zip/"),"unexpected artifact directory")
                continue
            if kind=="cli":
                parent=str(name.parent)
                allowed="dist-cli-zip" if name.name.endswith((".zip",".zip.sha256")) else "dist-cli-installers"
                require(parent in (".",allowed),"unexpected artifact directory")
            else:require(str(name.parent)==".","unexpected artifact directory")
            base=name.name
            mode=info.external_attr>>16
            require(base in expected and base not in seen and stat.S_IFMT(mode) in (0,stat.S_IFREG) and
                    0<info.file_size<=MEMBER_MAX and (info.flag_bits&1)==0,"unexpected duplicate, nonregular, oversized or encrypted artifact member")
            seen.add(base)
            dest=out/base
            with z.open(info) as src,dest.open("xb") as dst:
                shutil.copyfileobj(src,dst,1024*1024)
            require(dest.stat().st_size==info.file_size,"artifact member byte count mismatch")
    require(seen==expected,"artifact file set mismatch")

def check_checksum(path,sidecar):
    require(sidecar.is_file() and sidecar.stat().st_size<=4096,"invalid checksum sidecar")
    digest=sha(path)
    require(sidecar.read_bytes() in (f"{digest}  {path.name}\n".encode("ascii"),f"{digest}  {path.name}\r\n".encode("ascii")),"inner SHA-256 mismatch")
    return digest

def receipt_base(path,plan,platform,status):
    r=json_bytes(path.read_bytes())
    require(r.get("commit")==plan["target_sha"] and r.get("platform")==platform and r.get("version")==VERSION and r.get("status")==status,
            "receipt does not attest exact target and native smoke")
    c=r.get("compiler_sha256")
    require(isinstance(c,dict) and set(c)=={"dur","dur-genesis"} and all(hash_value(v) for v in c.values()) and c["dur"]!=c["dur-genesis"],"invalid compiler hashes")
    return r

def check_cli_zip(path,plan,platform,expected_genesis):
    """Validate existing historical CLI ZIP manifest and each bounded regular member."""
    with zipfile.ZipFile(path) as z:
        members=z.infolist()
        require(1<len(members)<=512,"CLI ZIP member count")
        names=set();hashed={}
        for rec in members:
            name=PurePosixPath(rec.filename)
            require(rec.orig_filename==rec.filename and not name.is_absolute() and "\\" not in rec.filename and
                    all(x not in ("",".","..") for x in rec.filename.split("/")) and not rec.is_dir() and rec.filename not in names and
                    stat.S_IFMT(rec.external_attr>>16)==stat.S_IFREG and rec.file_size<=128*1024*1024 and rec.flag_bits&1==0,"unsafe CLI ZIP member")
            names.add(rec.filename)
            if rec.filename=="MANIFEST.json":
                require(rec.file_size<=JSON_MAX,"oversize CLI manifest")
                manifest=json_bytes(z.read(rec))
            else:
                with z.open(rec) as f:digest=hashlib.file_digest(f,"sha256").hexdigest()
                hashed[rec.filename]={"size":rec.file_size,"sha256":digest}
        require("MANIFEST.json" in names and manifest.get("schema")=="dur-genesis-package-v1" and
                manifest.get("version")==VERSION and manifest.get("commit")==plan["target_sha"] and manifest.get("platform")==platform and
                manifest.get("files")==hashed,"CLI ZIP manifest differs from bytes or target")
        genesis="bin/dur-genesis"+(".exe" if platform=="Windows-x64" else "")
        require(hashed.get(genesis,{}).get("sha256")==expected_genesis,"CLI ZIP and installed compiler differ")

def verify_inner(out,plan,platform):
    suffix=".dmg" if platform=="macOS-arm64" else ".exe"
    cli=f"DUR-Genesis-{VERSION}-{platform}.zip"
    studio=f"DUR-Studio-Genesis-{VERSION}-{platform}"
    cz=out/cli;sz=out/(studio+".zip")
    cli_inst=out/(f"DUR-Genesis-CLI-{VERSION}-{platform}"+suffix)
    studio_inst=out/(studio+suffix)
    cd=check_checksum(cz,out/(cli+".sha256"));sd=check_checksum(sz,out/(studio+".zip.sha256"))
    cr=receipt_base(out/(cli_inst.name+".json"),plan,platform,"native_installed_cli_smoke_passed")
    sr=receipt_base(out/(studio+".json"),plan,platform,"native_smoke_passed")
    ir=receipt_base(out/(studio_inst.name+".json"),plan,platform,"native_installed_app_smoke_passed")
    require(cr.get("archive_sha256")==cd and type(cr.get("installed_regular_files")) is int and cr["installed_regular_files"]>2 and
            sr.get("archive_sha256")==sd and sr.get("archive_bytes")==sz.stat().st_size and
            ir.get("archive_sha256")==sd and ir["compiler_sha256"]==sr["compiler_sha256"],"installer/ZIP receipt lineage mismatch")
    for binary,receipt in ((cli_inst,cr),(studio_inst,ir)):
        digest=check_checksum(binary,out/(binary.name+".sha256"))
        require(receipt.get("installer_sha256")==digest and receipt.get("installer_bytes")==binary.stat().st_size and
                receipt.get("scope","").startswith("developer preview only; no publisher signature or notarization;"),"installer receipt mismatch")
    check_cli_zip(cz,plan,platform,cr["compiler_sha256"]["dur-genesis"])

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None

class GitHub:
    def __init__(self,token):
        require(isinstance(token,str) and token,"GitHub Actions token unavailable")
        self.token=token
        self.opener=urllib.request.build_opener(NoRedirect)
    def headers(self):
        return {"Authorization":"Bearer "+self.token,"Accept":"application/vnd.github+json",
                "X-GitHub-Api-Version":"2022-11-28","User-Agent":"durveox-genesis-promotion"}
    def api(self,path,method="GET",body=None,allow_missing=False):
        require(path.startswith("/repos/"+REPO+"/"),"unexpected repository API path")
        req=urllib.request.Request("https://api.github.com"+path,
            data=None if body is None else json.dumps(body).encode("utf-8"),
            headers={**self.headers(),"Content-Type":"application/json"},method=method)
        try:
            with self.opener.open(req,timeout=60) as response:
                return json_bytes(response.read(JSON_MAX+1))
        except urllib.error.HTTPError as e:
            if allow_missing and e.code==404:return None
            raise RuntimeError(f"GitHub API {method} returned HTTP {e.code}") from None
    def download(self,artifact_id,dest,size,digest):
        req=urllib.request.Request(f"https://api.github.com/repos/{REPO}/actions/artifacts/{artifact_id}/zip",headers=self.headers())
        try:
            with self.opener.open(req,timeout=60):raise RuntimeError("artifact API did not redirect")
        except urllib.error.HTTPError as e:
            require(e.code in (301,302,303,307,308),"artifact download denied")
            url=e.headers.get("Location","")
        target=urllib.parse.urlsplit(url)
        require(target.scheme=="https" and target.hostname and not target.username and not target.password and
                (target.hostname.endswith(".blob.core.windows.net") or target.hostname.endswith(".actions.githubusercontent.com") or target.hostname=="github.com" or target.hostname.endswith(".githubusercontent.com")),"unexpected artifact storage redirect")
        # Never forward the Actions bearer token to the signed storage URL.
        with self.opener.open(urllib.request.Request(url,headers={"User-Agent":"durveox-genesis-promotion"}),timeout=120) as src,dest.open("xb") as dst:
            h=hashlib.sha256();count=0
            while chunk:=src.read(1024*1024):
                count+=len(chunk)
                require(count<=size and count<=ARTIFACT_MAX,"artifact exceeds pinned bytes")
                h.update(chunk);dst.write(chunk)
        require(count==size and h.hexdigest()==digest,"downloaded outer artifact differs from API digest")
    def upload(self,release_id,path):
        require(id_value(release_id),"invalid release ID")
        # Stream exact local bytes; never interpret an upload URL returned by an untrusted document.
        conn=http.client.HTTPSConnection("uploads.github.com",timeout=120)
        endpoint=f"/repos/{REPO}/releases/{release_id}/assets?"+urllib.parse.urlencode({"name":path.name})
        try:
            conn.putrequest("POST",endpoint)
            for k,v in {**self.headers(),"Content-Type":"application/octet-stream","Content-Length":str(path.stat().st_size)}.items():conn.putheader(k,v)
            conn.endheaders()
            with path.open("rb") as f:
                while chunk:=f.read(1024*1024):conn.send(chunk)
            response=conn.getresponse();raw=response.read(JSON_MAX+1)
            require(response.status==201,"release asset upload failed")
            r=json_bytes(raw)
            require(r.get("name")==path.name and r.get("size")==path.stat().st_size and r.get("digest")=="sha256:"+sha(path),"uploaded asset digest mismatch")
        finally:conn.close()

def tag_for(plan):return f"genesis-v{VERSION}-phase{plan['phase']}"

def release_notes(plan):
    lines=["# DUR 3.0 Genesis — developer preview",
           "",f"Exact qualified commit: `{plan['target_sha']}`. Experimental phase {plan['phase']}; not a Stable release.",
           "Native CLI and Studio installers for macOS ARM64 and Windows x64; portable ZIPs retained.",
           "No publisher signature or notarization. Verify supplied SHA-256 files; do not bypass OS protections.",
           "Each installer passed native installed-app/CLI smoke on CI, not every personal device.",
           "", "## Exact CI gates"]
    lines += [f"- {name}: https://github.com/{REPO}/actions/runs/{run}" for name,run in sorted(plan["gates"].items())]
    lines += ["","## Exact CI artifacts"] + [f"- {name}: https://github.com/{REPO}/actions/artifacts/{artifact}" for name,artifact in sorted(plan["artifacts"].items())]
    return "\n".join(lines)+"\n"

def assert_absent(api,tag):
    escaped=urllib.parse.quote(tag,safe="")
    require(api.api(f"/repos/{REPO}/git/ref/tags/{escaped}",allow_missing=True) is None,"tag already exists; promotion refuses to overwrite")
    require(api.api(f"/repos/{REPO}/releases/tags/{escaped}",allow_missing=True) is None,"release already exists")
    # GET by tag may omit a draft. Enumerate bounded pages to refuse any
    # existing release with this tag, including unpublished partial drafts.
    for page in range(1,11):
        releases=api.api(f"/repos/{REPO}/releases?per_page=100&page={page}")
        require(isinstance(releases,list),"release list unavailable")
        require(not any(r.get("tag_name")==tag for r in releases),"release draft already exists")
        if len(releases)<100:return
    raise ValueError("release inventory exceeds bounded search")

def validate_assets(assets,files):
    expected={f.name:(f.stat().st_size,"sha256:"+sha(f)) for f in files}
    require(isinstance(assets,list) and len(assets)==len(expected),"release asset set mismatch")
    seen=set()
    for asset in assets:
        name=asset.get("name")
        require(name in expected and name not in seen and asset.get("state")=="uploaded" and
                (asset.get("size"),asset.get("digest"))==expected[name],"uploaded asset differs from exact file")
        seen.add(name)

def publish(api,plan,files):
    tag=tag_for(plan);assert_absent(api,tag)
    # No release is created until all artifacts have been validated by caller.
    receipt=api.api(f"/repos/{REPO}/releases","POST",{
        "tag_name":tag,"target_commitish":plan["target_sha"],"name":f"DUR 3.0 Genesis — Phase {plan['phase']} developer preview",
        "body":release_notes(plan),"draft":True,"prerelease":True,"make_latest":"false"})
    rid=receipt.get("id")
    require(id_value(rid) and receipt.get("draft") is True and receipt.get("prerelease") is True and
            receipt.get("tag_name")==tag and receipt.get("target_commitish")==plan["target_sha"],"draft receipt mismatch")
    # Failure leaves an unpublished draft for human review; no automatic deletion,
    # no replacement of existing artifacts or tags.
    for f in files:api.upload(rid,f)
    validate_assets(api.api(f"/repos/{REPO}/releases/{rid}/assets?per_page=100"),files)
    current=api.api(f"/repos/{REPO}/releases/{rid}")
    require(current.get("draft") is True and current.get("prerelease") is True and current.get("tag_name")==tag and
            current.get("target_commitish")==plan["target_sha"],"draft changed")
    ref=api.api(f"/repos/{REPO}/git/ref/tags/{tag}",allow_missing=True)
    require(ref is None or (ref.get("object",{}).get("type")=="commit" and ref.get("object",{}).get("sha")==plan["target_sha"]),
            "unexpected tag appeared during upload")
    result=api.api(f"/repos/{REPO}/releases/{rid}","PATCH",{"draft":False,"prerelease":True,"make_latest":"false"})
    require(result.get("draft") is False and result.get("prerelease") is True and result.get("tag_name")==tag,"publication receipt mismatch")
    ref=api.api(f"/repos/{REPO}/git/ref/tags/{tag}")
    require(ref.get("object",{}).get("type")=="commit" and ref.get("object",{}).get("sha")==plan["target_sha"],"published tag is not qualified SHA")
    print(f"Published experimental prerelease: {result.get('html_url')}")

def prepare(api,plan,out):
    assert_absent(api,tag_for(plan))
    commit=api.api(f"/repos/{REPO}/commits/{plan['target_sha']}")
    require(commit.get("sha")==plan["target_sha"],"target commit unavailable")
    for workflow,run_id in plan["gates"].items():
        validate_run(api.api(f"/repos/{REPO}/actions/runs/{run_id}"),plan,workflow)
        validate_jobs(api.api(f"/repos/{REPO}/actions/runs/{run_id}/jobs?filter=latest&per_page=100"))
    asset_manifest={}
    for name,(workflow,platform,kind) in artifact_specs().items():
        aid=plan["artifacts"][name]
        meta=api.api(f"/repos/{REPO}/actions/artifacts/{aid}");digest=validate_artifact(meta,plan,name)
        with tempfile.TemporaryDirectory(prefix="dur-outer-") as raw:
            outer=Path(raw)/"artifact.zip";api.download(aid,outer,meta["size_in_bytes"],digest)
            extract_outer(outer,out,platform,kind)
        asset_manifest[name]={"run_id":plan["gates"][workflow],"artifact_id":aid,"outer_sha256":digest}
    for platform in PLATFORMS:verify_inner(out,plan,platform)
    files=sorted(out.iterdir())
    inventory=out/"RELEASE-PROMOTION.json"
    inventory.write_text(json.dumps({"schema":"dur-genesis-release-promotion-v1","plan":plan,"artifacts":asset_manifest,
                                     "assets":{f.name:{"sha256":sha(f),"size":f.stat().st_size} for f in files}},sort_keys=True,indent=2)+"\n",encoding="utf-8")
    return [*files,inventory]

def main():
    require(os.environ.get("GITHUB_ACTIONS")=="true" and os.environ.get("GITHUB_REPOSITORY")==REPO and
            os.environ.get("GITHUB_REF")=="refs/heads/"+BRANCH and os.environ.get("GITHUB_EVENT_NAME") in ("push","workflow_dispatch"),
            "promotion only allowed on protected explicit release branch in GitHub Actions")
    plan=validate_plan(json_bytes(Path("release/promotion.json").read_bytes()))
    api=GitHub(os.environ.get("GH_TOKEN"))
    with tempfile.TemporaryDirectory(prefix="dur-release-assets-") as raw:
        out=Path(raw);files=prepare(api,plan,out);publish(api,plan,files)
if __name__=="__main__":main()
