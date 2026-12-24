#!/usr/bin/env python3
"""Verify then execute a trusted local Genesis release package on its native host.

The manifest is an integrity inventory, NOT a signature or source provenance.
Use only an authorized build or a checksum obtained through a trusted channel.
"""
import argparse
import base64
import hashlib
import io
import json
from pathlib import Path
import platform
import re
import stat
import struct
import subprocess
import sys
import tempfile
import zipfile

HERE = Path(__file__).resolve().parents[2]
BIN = "bin/dur-genesis"
EXAMPLES = {
    "morph_demo": (1,42), "calls_demo": (2,49), "branch_demo": (3,42),
    "nested_demo": (4,4), "divrem_demo": (5,-32), "bitwise_demo": (6,11), "shift_demo": (7,22), "logical_demo": (5,42), "bool_demo": (5,42), "generic_demo": (2,42),
}
BASE = "examples/genesis/"
SENTINEL = "tools/genesis/sentinel/"
SENTINEL_PAYLOAD = {
    SENTINEL+"sentinel.py", SENTINEL+"verify_source.py", SENTINEL+"verify_inventory.py", SENTINEL+"verify_ir_equivalence.py", SENTINEL+"proof-l4-neutral-identities.md", SENTINEL+"proof-l4-checked-constants.md", SENTINEL+"verify_typed_boolean_equivalence.py", SENTINEL+"proof-l4-ir8-bool.md", SENTINEL+"README.md",
    SENTINEL+"verify_typed_i64_locals.py", SENTINEL+"proof-l4-ir8-i64-linear-locals.md",
    SENTINEL+"verify_typed_i64_smt.py", SENTINEL+"proof-l4-ir8-i64-qfbv-z3.md",
    SENTINEL+"fixtures/typed-smt-before.dur", SENTINEL+"fixtures/typed-smt-before.durir",
    SENTINEL+"fixtures/typed-smt-equivalent.dur", SENTINEL+"fixtures/typed-smt-equivalent.durir",
    SENTINEL+"fixtures/typed-smt-mutant.dur", SENTINEL+"fixtures/typed-smt-mutant.durir",
    SENTINEL+"fixtures/typed-locals-before.dur", SENTINEL+"fixtures/typed-locals-before.durir",
    SENTINEL+"fixtures/typed-locals-after.dur", SENTINEL+"fixtures/typed-locals-after.durir",
    SENTINEL+"sentinel_typed_i64.py", SENTINEL+"proof-l5-ir8-typed-i64.md",
    SENTINEL+"sentinel_typed_i64_elf.py", SENTINEL+"proof-l5-ir8-typed-i64-elf.md", SENTINEL+"fixtures/typed-i64-leaves.elf.b64",
    SENTINEL+"sentinel_typed_i64_checked.py", SENTINEL+"proof-l5-ir8-typed-i64-checked.md",
    SENTINEL+"fixtures/typed-i64-checked.dur", SENTINEL+"fixtures/typed-i64-checked.durir",
    SENTINEL+"fixtures/typed-i64-checked.macho.b64", SENTINEL+"fixtures/typed-i64-checked.elf.b64",
    SENTINEL+"fixtures/typed-i64-leaves.dur", SENTINEL+"fixtures/typed-i64-leaves.durir",
    SENTINEL+"fixtures/typed-i64-leaves.macho.b64",
    SENTINEL+"proof-divrem.md", SENTINEL+"fixtures/divrem.dur",
    SENTINEL+"fixtures/divrem.durir", SENTINEL+"fixtures/divrem.macho.b64",
    SENTINEL+"proof-bitwise.md", SENTINEL+"fixtures/bitwise.dur",
    SENTINEL+"fixtures/bitwise.durir", SENTINEL+"fixtures/bitwise.macho.b64",
    SENTINEL+"proof-shifts.md", SENTINEL+"fixtures/shifts.dur",
    SENTINEL+"fixtures/shifts.durir", SENTINEL+"fixtures/shifts.macho.b64",
    SENTINEL+"proof-bitwise-compose.md", SENTINEL+"fixtures/bitwise-compose.dur",
    SENTINEL+"fixtures/bitwise-compose.durir", SENTINEL+"fixtures/bitwise-compose.macho.b64",
}
PAYLOAD = {BIN,"LICENSE","THIRD_PARTY_NOTICES.txt","README.md","docs/GENESIS-QUICKSTART-RU.md","docs/DUR-3.0-GENESIS-RU.md",
           "tools/genesis/time_machine.py",BASE+"import/square.c",BASE+"import/square.rs", BASE+"import/mask.py",BASE+"import/literal_shift.rs",BASE+"import/literal_shift.py", BASE+"import/typed_bool.c", BASE+"import/typed_bool.rs", BASE+"import/typed_bool.py", BASE+"import/typed_bool.go", BASE+"import/typed_i64.py", BASE+"import/typed_i64.go", BASE+"import/typed_i64.c", BASE+"import/typed_i64.rs", BASE+"import/typed_static_ops.go", BASE+"import/typed_static_ops.rs", BASE+"import/typed_local_witness.rs", BASE+"import/typed_local_witness.go", BASE+"import/typed_local_witness.c", BASE+"import/typed_local_witness.py", BASE+"import/typed_tuple_local.py", BASE+"import/typed_rust_array.rs", BASE+"import/typed_rust_mutation.rs", BASE+"import/typed_go_mutation.go", BASE+"import/typed_rust_joins.rs",
           *(BASE+n+".dur" for n in EXAMPLES), BASE+"typed_demo.dur", BASE+"typed_lazy_demo.dur", BASE+"typed_generic_demo.dur", BASE+"typed_multi_generic_demo.dur", BASE+"typed_nested_generic_demo.dur", BASE+"typed_tuple_demo.dur", BASE+"typed_nested_tuple_demo.dur", BASE+"typed_record_demo.dur", BASE+"typed_array_demo.dur", BASE+"typed_mutation_demo.dur", BASE+"typed_join_demo.dur", BASE+"typed_range_demo.dur", BASE+"typed_sequential_join_demo.dur", BASE+"typed_enum_demo.dur", BASE+"typed_chain_contract.dur", *SENTINEL_PAYLOAD}
LIMIT = 128*1024*1024
SHA = re.compile(r"[0-9a-f]{40}")


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def unique_object(items):
    result = {}
    for key,value in items:
        require(key not in result, f"duplicate JSON key {key}")
        result[key]=value
    return result


def binary_platform(data, target):
    if target=="Linux-x64":
        require(len(data)>=64 and data[:7]==b"\x7fELF\x02\x01\x01","not a 64-bit little-endian ELF")
        kind, arch, version = struct.unpack_from("<HHI",data,16)
        phoff=struct.unpack_from("<Q",data,32)[0]
        ehsize, phsize, phnum=struct.unpack_from("<HHH",data,52)
        require(kind in (2,3) and arch==62 and version==1 and ehsize==64 and phsize==56 and
                phnum>0 and phoff>=64 and phoff+phsize*phnum<=len(data),"not a Linux x86-64 ELF executable")
    elif target=="macOS-arm64":
        require(len(data)>=32 and data[:4]==b"\xcf\xfa\xed\xfe","not a thin little-endian Mach-O")
        arch,_,kind,ncmds,cmdsize=struct.unpack_from("<IIIII",data,4)
        require(arch==0x100000c and kind==2 and ncmds>0 and
                cmdsize>=8*ncmds and 32+cmdsize<=len(data),"not an ARM64 Mach-O executable")
    else:
        raise ValueError("unsupported platform")

def inspect(archive,target,commit,expected_checksum=None):
    require(SHA.fullmatch(commit),"expected commit is not a full lowercase SHA")
    st=archive.lstat()
    require(stat.S_ISREG(st.st_mode) and st.st_size<=LIMIT,"archive is not a bounded regular file")
    with archive.open("rb") as f:
        snapshot=f.read(LIMIT+1)
    require(len(snapshot)==st.st_size,"archive changed while reading")
    if expected_checksum:
        with expected_checksum.open("rb") as f:
            wanted=f.read(4096)
        require(wanted==f"{sha(snapshot)}  {archive.name}\n".encode("ascii"),"archive checksum mismatch")
    with zipfile.ZipFile(io.BytesIO(snapshot)) as z:
        records=z.infolist()
        require(len(records)==len(PAYLOAD)+1,"wrong member count")
        names=set()
        payload={}
        for rec in records:
            name=rec.filename
            require(rec.orig_filename==name and name in PAYLOAD|{"MANIFEST.json"} and name not in names,
                    f"unexpected, noncanonical or duplicate path: {name!r}")
            names.add(name)
            mode=(0o755 if name==BIN else 0o644)|stat.S_IFREG
            require(rec.create_system==3 and rec.external_attr>>16==mode and not rec.is_dir(),
                    f"wrong type or permissions: {name}")
            require(rec.date_time==(1980,1,1,0,0,0),"unexpected ZIP timestamp")
            require(not (rec.flag_bits&1) and rec.compress_type==zipfile.ZIP_STORED,
                    f"unsupported ZIP member: {name}")
            require(0<rec.file_size<=(LIMIT if name==BIN else 2*1024*1024),f"invalid member size: {name}")
            with z.open(rec) as f:
                data=f.read(rec.file_size+1)
            require(len(data)==rec.file_size,"ZIP size mismatch")
            payload[name]=data
        require(names==PAYLOAD|{"MANIFEST.json"},"incomplete package")
    manifest=json.loads(payload.pop("MANIFEST.json"),object_pairs_hook=unique_object)
    require(isinstance(manifest,dict) and set(manifest)=={"schema","version","platform","commit","files"},"unexpected manifest fields")
    require(manifest["schema"]=="dur-genesis-package-v1" and manifest["version"]=="3.0.0-dev",
            "wrong package schema or version")
    require(manifest["platform"]==target and manifest["commit"]==commit,"wrong platform or commit")
    require(isinstance(manifest["files"],dict) and set(manifest["files"])==PAYLOAD,"manifest inventory mismatch")
    for name,value in payload.items():
        rec=manifest["files"][name]
        require(isinstance(rec,dict) and set(rec)=={"size","sha256"} and type(rec["size"]) is int and
                rec["size"]==len(value) and rec["sha256"]==sha(value),f"manifest hash/size mismatch: {name}")
    binary_platform(payload[BIN],target)
    trusted_inputs(payload)
    return payload


def trusted_inputs(payload):
    # Only checked-in examples, timeline and Sentinel files are used as inputs.
    # Also enforce inventory when called directly by acceptance automation.
    require(set(payload)==PAYLOAD,"incomplete or unexpected smoke payload")
    for name,data in payload.items():
        if name.startswith(BASE) or name in ("tools/genesis/time_machine.py","THIRD_PARTY_NOTICES.txt") or name in SENTINEL_PAYLOAD:
            require((HERE/name).read_bytes()==data,f"trusted fixture differs from checkout: {name}")


def host_matches(target):
    host=(platform.system(),platform.machine().lower())
    return ((target=="Linux-x64" and host in (("Linux","x86_64"),("Linux","amd64"))) or
            (target=="macOS-arm64" and host==("Darwin","arm64")))


def smoke(data,target):
    trusted_inputs(data)
    binary_platform(data[BIN],target)
    require(host_matches(target),f"native host does not match {target}")
    n=0
    with tempfile.TemporaryDirectory() as td:
        root=Path(td)
        for name,value in data.items():
            dest=root/name
            dest.parent.mkdir(parents=True,exist_ok=True)
            dest.write_bytes(value)
            dest.chmod(0o755 if name==BIN else 0o644)
        cli=root/BIN
        def run(*args,exe=cli,code=0):
            p=subprocess.run([exe,*args],cwd=root,capture_output=True,timeout=60)
            require(p.returncode==code,f"failed {args}: {p.returncode} {p.stderr[:500]!r}")
            return p.stdout
        def check(ok,msg):
            nonlocal n
            require(ok,msg)
            n+=1
        check(b"3.0.0-dev" in run("--version"),"compiler version")
        caps=json.loads(run("capabilities"))
        check("DURIR 5 i64-checked" in caps["formats"],"IR5 capability")
        for stage,(version,result) in EXAMPLES.items():
            source=root/BASE/(stage+".dur")
            wire=run("ir",source)
            check(wire.startswith(f"DURIR {version} ".encode()),"canonical profile")
            check(json.loads(run("run",source))["value"]==str(result),"VM value")
            go=run("convert",source,"--to","go")
            check(b"package main" in go and b"func " in go,f"Go export text {stage}")
            for lang,suffix,compiler in [("c","c","cc"),("rust","rs","rustc"),("python","py",None)]:
                dest=root/f"{stage}-{lang}.{suffix}"
                run("convert",source,"--to",lang,"--out",dest)
                native=root/f"{stage}-{lang}"
                if compiler:
                    extra = ["--crate-name","genesis_smoke"] if lang=="rust" else ["-std=c11"]
                    run(dest,*extra,"-o",native,exe=compiler)
                    result_text=run(exe=native)
                else:
                    result_text=run(dest,exe=sys.executable)
                check(result_text==f"{result}\n".encode(),f"native {lang} {stage}")
        typed=root/BASE/"typed_demo.dur"
        typed_wire=root/"typed.durir"; typed_wire.write_bytes(run("typed","ir",typed))
        check(typed_wire.read_bytes().startswith(b"DURIR 8 i64-bool-checked\n"),"typed IR8 wire")
        check(json.loads(run("typed","run",typed))["value"]=={"int":"42"},"typed main value")
        check(json.loads(run("typed","run",typed_wire,"--function","flip","--arg","false"))["value"]=={"bool":True},"typed Boolean return")
        check(json.loads(run("typed","run",typed_wire,"--function","guard","--arg","false","--arg","0"))["value"]=={"bool":False},"typed lazy path")
        check(json.loads(run("typed","run",typed_wire,"--function","guard","--arg","true","--arg","0"))["trap"]["kind"]=="division_by_zero","typed selected trap")
        run("typed","run",typed_wire,"--function","flip","--arg","0",code=1)
        run("check",typed_wire,code=1)
        recovered=root/"typed-recovered.dur";run("typed","recover",typed_wire,"--out",recovered)
        check(json.loads(run("typed","run",recovered))["value"]=={"int":"42"},"typed recovery")
        check(json.loads(run("typed","shield",typed_wire))["profile"]=="genesis-typed-shield-v1","typed Shield report")
        for lang,suffix,compiler in [("c","c","cc"),("rust","rs","rustc"),("python","py",None)]:
            dest=root/f"typed-{lang}.{suffix}"
            run("typed","convert",typed_wire,"--to",lang,"--out",dest)
            if compiler:
                native=root/f"typed-{lang}"; extra=["--crate-name","typed_smoke"] if lang=="rust" else ["-std=c11"]
                run(dest,*extra,"-o",native,exe=compiler);native_output=run(exe=native)
            else:native_output=run(dest,exe=sys.executable)
            check(native_output==b"42\n",f"typed native {lang}")
        check(b"package main" in run("typed","convert",typed_wire,"--to","go"),"typed Go text")
        logical=root/BASE/"logical_demo.dur"
        for fn,x,want in [("guard",0,21),("guard",2,21),("guard",3,0),
                          ("andguard",0,0),("andguard",2,21),("andguard",3,0)]:
            observed=json.loads(run("run",logical,"--function",fn,"--arg",str(x)))
            check(observed["outcome"]=="returned" and observed["value"]==str(want),f"short circuit {fn}({x})")
        for lang,suffix in [("c","c"),("rust","rs")]:
            dest=root/f"recovered-{lang}.dur"
            run("import-source",root/BASE/"import"/f"square.{suffix}","--from",lang,"--out",dest)
            check(json.loads(run("run",dest))["value"]=="49",f"{lang} import")
        for lang,suffix,source_text in [
            ("c","c","int64_t main(void) { return ~0 & 7 ^ 1; }"),
            ("rust","rs","fn main() -> i64 { !0i64 & 7i64 ^ 1i64 }"),
        ]:
            input_file=root/f"source-bitwise.{suffix}"
            input_file.write_bytes(source_text.encode("ascii"))
            dest=root/f"bitwise-recovered-{lang}.dur"
            run("import-source",input_file,"--from",lang,"--out",dest)
            check(run("ir",dest).startswith(b"DURIR 6 i64-checked") and json.loads(run("run",dest))["value"]=="6",f"IR6 {lang} source import")
        dest=root/"python-source-mask.dur"
        run("import-source",root/BASE/"import/mask.py","--from","python","--out",dest)
        check(run("ir",dest).startswith(b"DURIR 6 i64-checked") and json.loads(run("run",dest))["value"]=="8","Python source import IR6")
        for lang,suffix in [("rust","rs"),("python","py")]:
            dest=root/f"literal-shift-{lang}.dur"
            run("import-source",root/BASE/"import"/f"literal_shift.{suffix}","--from",lang,"--out",dest)
            check(run("ir",dest).startswith(b"DURIR 7 i64-checked") and json.loads(run("run",dest))["value"]=="42",f"safe foreign literal shift {lang}")
        for lang,suffix in [("c","c"),("rust","rs"),("python","py"),("go","go")]:
            target=root/f"metadata.{suffix}"
            run("typed","convert",typed_wire,"--to",lang,"--out",target)
            dest=root/f"metadata-recovered-{lang}.dur"
            run("typed","import",target,"--from",lang,"--ir",typed_wire,"--out",dest)
            check(json.loads(run("typed","run",dest))["value"]=={"int":"42"},f"typed metadata import {lang}")
            target.write_bytes(target.read_bytes()+b"\n")
            run("typed","import",target,"--from",lang,"--ir",typed_wire,code=1)
            check(True,f"typed metadata edit refusal {lang}")
        for lang,suffix in [("c","c"),("rust","rs"),("python","py"),("go","go")]:
            dest=root/f"typed-source-{lang}.dur"
            run("typed","import-source",root/BASE/"import"/f"typed_bool.{suffix}","--from",lang,"--out",dest)
            check(json.loads(run("typed","run",dest,"--function","flip","--arg","false"))["value"]=={"bool":True},f"typed source-only {lang}")
        lazy=root/BASE/"typed_lazy_demo.dur"
        check(json.loads(run("typed","run",lazy))["value"]=={"int":"42"},"typed lazy return main")
        check(json.loads(run("typed","run",lazy,"--function","guard","--arg","false","--arg","0"))["value"]=={"bool":False},"typed lazy return skipped trap")
        check(json.loads(run("typed","run",lazy,"--function","guard","--arg","true","--arg","0"))["trap"]["kind"]=="division_by_zero","typed lazy return reached trap")
        generic=root/BASE/"typed_generic_demo.dur"
        check(json.loads(run("typed","run",generic))["value"]=={"int":"42"},"typed generic main")
        check(json.loads(run("typed","run",generic,"--function","select_value","--arg","false"))["value"]=={"bool":False},"typed generic Bool specialization")
        multi=root/BASE/"typed_multi_generic_demo.dur"
        check(json.loads(run("typed","run",multi))["value"]=={"int":"42"},"typed multi generic main")
        check(json.loads(run("typed","run",multi,"--function","choose__genesis_bool","--arg","false","--arg","true","--arg","false"))["value"]=={"bool":False},"typed multi generic Bool name")
        check(json.loads(run("typed","run",multi,"--function","choose__genesis_i64","--arg","true","--arg","-7","--arg","42"))["value"]=={"int":"-7"},"typed multi generic i64 name")
        i64_recovered=root/"typed-i64-source.dur"
        run("typed","import-source",root/BASE/"import"/"typed_i64.py","--from","python","--out",i64_recovered)
        check(json.loads(run("typed","run",i64_recovered))["value"]=={"int":"42"},"typed Python i64 source")
        nested_generic=root/BASE/"typed_nested_generic_demo.dur"
        check(json.loads(run("typed","run",nested_generic))["value"]=={"int":"42"},"typed nested generic main")
        check(json.loads(run("typed","run",nested_generic,"--function","wrap__genesis_bool","--arg","false"))["value"]=={"bool":False},"typed nested generic Bool")
        go_i64=root/"typed-i64-go-source.dur"
        run("typed","import-source",root/BASE/"import"/"typed_i64.go","--from","go","--out",go_i64)
        check(json.loads(run("typed","run",go_i64))["value"]=={"int":"42"},"typed Go i64 source")
        for lang,suffix in [("c","c"),("rust","rs")]:
            foreign_i64=root/f"typed-i64-{lang}-source.dur"
            run("typed","import-source",root/BASE/"import"/f"typed_i64.{suffix}","--from",lang,"--out",foreign_i64)
            check(json.loads(run("typed","run",foreign_i64))["value"]=={"int":"42"},f"typed {lang} i64 source")
        tuple_demo=root/BASE/"typed_tuple_demo.dur"
        check(json.loads(run("typed","run",tuple_demo))["value"]=={"int":"42"},"typed immutable tuple main")
        for lang,suffix in [("go","go"),("rust","rs")]:
            static_ops=root/f"typed-static-{lang}.dur"
            run("typed","import-source",root/BASE/"import"/f"typed_static_ops.{suffix}","--from",lang,"--out",static_ops)
            check(json.loads(run("typed","run",static_ops))["value"]=={"int":"42"},f"typed {lang} static shift")
        nested_tuple=root/BASE/"typed_nested_tuple_demo.dur"
        check(json.loads(run("typed","run",nested_tuple))["value"]=={"int":"42"},"typed nested immutable tuple")
        check(json.loads(run("typed","run",root/BASE/"typed_record_demo.dur"))["value"]=={"int":"42"},"typed immutable record")
        check(json.loads(run("typed","run",root/BASE/"typed_array_demo.dur"))["value"]=={"int":"42"},"typed immutable array")
        check(json.loads(run("typed","run",root/BASE/"typed_mutation_demo.dur"))["value"]=={"int":"42"},"typed mutable linear scalar")
        tuple_import=root/"typed-python-tuple.dur"
        run("typed","import-source",root/BASE/"import"/"typed_tuple_local.py","--from","python","--out",tuple_import)
        check(json.loads(run("typed","run",tuple_import))["value"]=={"int":"42"},"typed Python immutable tuple source")
        check(json.loads(run("typed","run",root/BASE/"typed_join_demo.dur"))["value"]=={"int":"42"},"typed bounded conditional join")
        check(json.loads(run("typed","run",root/BASE/"typed_range_demo.dur"))["value"]=={"int":"42"},"typed bounded literal range")
        rust_mutation=root/"typed-rust-mutation.dur"
        run("typed","import-source",root/BASE/"import"/"typed_rust_mutation.rs","--from","rust","--out",rust_mutation)
        check(json.loads(run("typed","run",rust_mutation))["value"]=={"int":"42"},"typed Rust linear mutation source")
        check(json.loads(run("typed","run",root/BASE/"typed_sequential_join_demo.dur"))["value"]=={"int":"42"},"typed sequential scalar joins")
        go_mutation=root/"typed-go-mutation.dur"
        run("typed","import-source",root/BASE/"import"/"typed_go_mutation.go","--from","go","--out",go_mutation)
        check(json.loads(run("typed","run",go_mutation))["value"]=={"int":"42"},"typed Go linear mutation source")
        check(json.loads(run("typed","run",root/BASE/"typed_enum_demo.dur"))["value"]=={"int":"42"},"typed local fieldless enum")
        rust_joins=root/"typed-rust-joins.dur"
        run("typed","import-source",root/BASE/"import"/"typed_rust_joins.rs","--from","rust","--out",rust_joins)
        check(json.loads(run("typed","run",rust_joins))["value"]=={"int":"84"},"typed Rust conditional writes")
        rust_array=root/"typed-rust-array.dur"
        run("typed","import-source",root/BASE/"import"/"typed_rust_array.rs","--from","rust","--out",rust_array)
        check(json.loads(run("typed","run",rust_array))["value"]=={"int":"42"},"typed Rust fixed array source")
        contract=root/"chain-contract.durir"
        contract.write_bytes(run("typed","ir",root/BASE/"typed_chain_contract.dur"))
        cp=sha(contract.read_bytes())
        initial=root/"chain-initial";initial.mkdir();next_dir=root/"chain-next";next_dir.mkdir()
        run("chain","init",contract,"--contract-sha256",cp,"--value","10","--into",initial)
        old=initial/"state.dcs";sp=sha(old.read_bytes())
        run("chain","batch",old,"--state-sha256",sp,"--gas","100","--input","2","--input","-5","--input","35","--into",initial)
        batch=initial/"batch.dct";bp=sha(batch.read_bytes())
        run("chain","replay",contract,old,batch,"--contract-sha256",cp,"--state-sha256",sp,"--batch-sha256",bp,"--into",next_dir)
        state=next_dir/"state.dcs";run("chain","verify",contract,old,batch,state,"--contract-sha256",cp,"--state-sha256",sp,"--batch-sha256",bp)
        check(len(state.read_bytes())==84 and int.from_bytes(state.read_bytes()[44:52],"little",signed=True)==42 and int.from_bytes(state.read_bytes()[36:44],"little")==3,"typed local chain verified replay")
        run("chain","replay",contract,old,batch,"--contract-sha256",cp,"--state-sha256",sp,"--batch-sha256",bp,"--into",next_dir,code=1)
        check(sha(old.read_bytes())==sp and sha(batch.read_bytes())==bp,"typed chain no-clobber and input unchanged")


        for lang,suffix in [("go","go"),("rust","rs"),("c","c"),("python","py")]:
            local_witness=root/f"typed-local-{lang}.dur"
            run("typed","import-source",root/BASE/"import"/f"typed_local_witness.{suffix}","--from",lang,"--out",local_witness)
            wire=run("typed","ir",local_witness)
            check(json.loads(run("typed","run",local_witness))["value"]=={"int":"42"} and b"bind 0" in wire and b"local 0" in wire and b"shl" in wire,f"typed {lang} local witness")
        typed_project=root/"typed-dpm-smoke"
        run("typed","new",typed_project)
        starter=typed_project/"main.dur"
        starter.write_bytes(starter.read_bytes()+b"\nint test_ready(){if(ready(true)){return 0;}else{return 1;}}\n")
        run("typed","project","lock",typed_project)
        lock2=(typed_project/"dur.lock").read_bytes()
        run("typed","project","check",typed_project)
        run("typed","project","build",typed_project)
        check(lock2.startswith(b"DURLOCK 2\nprofile typed\n") and json.loads(run("typed","project","run",typed_project))["value"]=={"int":"42"} and json.loads(run("typed","run",typed_project/"project.durir"))["value"]=={"int":"42"}, "typed DPM locked project")
        suite2=json.loads(run("typed","project","test",typed_project))
        check(suite2["profile"]=="genesis-typed-project-test-v1" and suite2["passed"]==1, "typed DPM suite")
        run("project","check",typed_project,code=1)
        run("typed","project","lock",typed_project,code=1)
        check((typed_project/"dur.lock").read_bytes()==lock2,"typed DPM lock no-clobber and legacy refusal")
        dpm3=root/"typed-multi-source-smoke";dpm3.mkdir()
        (dpm3/"dur.project").write_bytes(b"DURPROJECT 3\nname smoke\nversion 0.1.0\nprofile typed\nentry main.dur\nmodule lib.dur\n")
        (dpm3/"main.dur").write_bytes(b"int main(){return answer();}")
        (dpm3/"lib.dur").write_bytes(b"int answer(){return 42;} int test_lib(){return answer()-42;}")
        run("typed","project","lock",dpm3)
        lock3=(dpm3/"dur.lock").read_bytes();check(lock3.startswith(b"DURLOCK 3\nprofile typed\n") and b"source lib.dur " in lock3,"typed project v3 exact lock")
        run("typed","project","check",dpm3);run("typed","project","build",dpm3)
        check(json.loads(run("typed","project","run",dpm3))["value"]=={"int":"42"} and json.loads(run("typed","run",dpm3/"project.durir"))["value"]=={"int":"42"},"typed project v3 cross-file run")
        check(json.loads(run("typed","project","test",dpm3))["passed"]==1,"typed project v3 cross-file suite")
        external_pin=sha(lock3)
        verified=json.loads(run("typed","project","verify",dpm3,"--lock-sha256",external_pin,"--budget","100"))
        executed=json.loads(run("typed","project","run-verified",dpm3,"--lock-sha256",external_pin,"--budget","100"))
        check(verified["lock_sha256"]==external_pin and verified["executed"] is False and verified["artifact_verified"] and executed["executed"] is True and executed["value"]=={"int":"42"} and executed["fuel_used"]<=verified["max_fuel"],"typed DPM3 pinned verify and bounded run")
        run("typed","project","verify",dpm3,"--lock-sha256","0"*64,"--budget","100",code=1)
        check((dpm3/"dur.lock").read_bytes()==lock3,"typed DPM3 wrong independent pin refused without mutation")
        packed=json.loads(run("typed","project","pack",dpm3,"--lock-sha256",external_pin,"--budget","100"))
        pkg=dpm3/"project.durpkg";pinhash=sha(pkg.read_bytes())
        package_verified=json.loads(run("typed","package","verify",pkg,"--sha256",pinhash,"--budget","100"))
        into=root/"reviewed-package-ir";into.mkdir()
        imported_pkg=json.loads(run("typed","package","import",pkg,"--sha256",pinhash,"--budget","100","--into",into))
        check(all(x["executed"] is False for x in (packed,package_verified,imported_pkg)) and package_verified["package_sha256"]==pinhash and (into/"project.durir").read_bytes()==(dpm3/"project.durir").read_bytes() and json.loads(run("typed","run",into/"project.durir"))["value"]=={"int":"42"},"typed DPM3 portable pinned package")
        run("typed","package","verify",pkg,"--sha256","0"*64,"--budget","100",code=1)
        run("typed","package","import",pkg,"--sha256",pinhash,"--budget","100","--into",into,code=1)
        check((into/"project.durir").read_bytes()==(dpm3/"project.durir").read_bytes(),"typed package wrong pin/no-clobber")


        inventory=json.loads(run("typed","project","inventory",dpm3))
        check(inventory["manifest_format"]==3 and inventory["lock_verified"] and inventory["lock_sha256"]==sha(lock3) and [x["file"] for x in inventory["sources"]]==["main.dur","lib.dur"],"typed project v3 exact inventory")
        (dpm3/"lib.dur").write_bytes((dpm3/"lib.dur").read_bytes()+b"\n")
        run("typed","project","check",dpm3,code=1)
        check((dpm3/"dur.lock").read_bytes()==lock3,"typed project v3 stale lock refusal")
        project=root/"dpm-smoke"
        run("new",project);run("project","lock",project);run("project","check",project);run("project","build",project)
        lock=(project/"dur.lock").read_bytes()
        check(lock.startswith(b"DURLOCK 1\n") and json.loads(run("project","run",project))["value"]=="42" and json.loads(run("run",project/"project.durir"))["value"]=="42","Genesis DPM locked project")
        run("project","lock",project,code=1)
        check((project/"dur.lock").read_bytes()==lock,"DPM no-clobber lock")
        suite=root/"dpm-suite";run("new",suite)
        (suite/"main.dur").write_bytes(b"int test_b(){return 0;} int test_a(){return 7-7;} int main(){return 42;}\n")
        run("project","lock",suite)
        before={p.name:p.read_bytes() for p in suite.iterdir()}
        report=json.loads(run("project","test",suite))
        check(report["profile"]=="genesis-project-test-v1" and report["status"]=="passed" and report["passed"]==2 and report["failed"]==0 and [r["name"] for r in report["tests"]]==["test_a","test_b"],"DPM actual test suite")
        check(before=={p.name:p.read_bytes() for p in suite.iterdir()},"DPM tests read-only")
        failed=root/"dpm-fail";run("new",failed)
        (failed/"main.dur").write_bytes(b"int test_a(){return 1;} int test_b(){return 0;} int main(){return 42;}\n")
        run("project","lock",failed)
        bad=json.loads(run("project","test",failed,code=1))
        check(bad["status"]=="failed" and bad["passed"]==1 and bad["failed"]==1 and bad["total"]==2,"DPM failed suite returns nonzero")

        shift=root/BASE/"shift_demo.dur"
        for fn,a,b,kind in [("shiftleft","1","63","overflow"),("shiftleft","1","-1","invalid_shift"),("shiftright","-1","64","invalid_shift")]:
            report=json.loads(run("run",shift,"--function",fn,"--arg",a,"--arg",b,"--trace","16"))
            check(report["outcome"]=="trapped" and report["trap"]["kind"]==kind,f"IR7 {fn}: {kind}")
        source=root/BASE/"divrem_demo.dur"
        for fn in ("quotient","remainder"):
            for a,b,kind in [("7","0","division_by_zero"),("-9223372036854775808","-1","overflow")]:
                trace=run("run",source,"--function",fn,"--arg",a,"--arg",b,"--trace","16")
                report=json.loads(trace)
                check(report["outcome"]=="trapped" and report["trap"]["kind"]==kind,f"{fn}: {kind}")
                path=root/"trace.json"; path.write_bytes(trace)
                check(b"event 4 |" in run(root/"tools/genesis/time_machine.py","show",path,"--at","4",exe=sys.executable),"timeline trap")
        # Execute only checker source matching the trusted checkout. The Mach-O
        # fixture is data: it is decoded, inspected and mutated, never executed.
        checker=root/SENTINEL/"verify_source.py"
        fixture=root/SENTINEL/"fixtures"
        obj=root/"divrem.o"
        object_bytes=base64.b64decode((fixture/"divrem.macho.b64").read_bytes())
        check(sha(object_bytes)=="454f5bfbe34553217e1cb5daf529169a1fe6ab9fba09ec9528854717a66edf3f",
              "pinned object hash")
        for fn,offset,size,kind in [("quotient",328,48,"checked-div"),("remainder",376,52,"checked-rem")]:
            obj.write_bytes(object_bytes)
            args=[checker,"--dur",cli,fixture/"divrem.dur",fixture/"divrem.durir",obj,fn]
            proof=json.loads(run(*args,exe=sys.executable))
            check(proof["status"]=="VERIFIED_LEAF" and proof["source_ir_match"] is True and
                  proof["checked_bytes"]==size and proof["object_offset"]==offset and
                  proof["proof_kind"]==kind and proof["compiler_sha256"]==sha(data[BIN]) and
                  proof["object_sha256"]==sha(object_bytes),
                  f"source-bound Sentinel {fn}")
            changed=bytearray(object_bytes)
            changed[offset+32]^=1  # one bit in the selected SDIV instruction
            obj.write_bytes(changed)
            refused=json.loads(run(*args,exe=sys.executable,code=2))
            check(refused["status"]=="UNVERIFIED" and refused["source_ir_match"] is True and
                  "proof_kind" not in refused and "checked_bytes" not in refused,
                  f"Sentinel rejects modified {fn}")
        # Independent exact direct-bitwise leaf template, with source replay
        # and a one-bit mutation of every selected leaf. Fixture never executes.
        object_bytes=base64.b64decode((fixture/"bitwise.macho.b64").read_bytes())
        check(sha(object_bytes)=="00b355c2a50e94af74498ed99b8239654c126d8ce0e65f3fb0dc0afd82a43a58","pinned IR6 object hash")
        obj=root/"bitwise.o"
        for fn,offset,kind in [("and_bits",392,"total-bitand"),("or_bits",440,"total-bitor"),("xor_bits",456,"total-bitxor"),("not_bits",424,"total-bitnot")]:
            obj.write_bytes(object_bytes)
            args=[checker,"--dur",cli,fixture/"bitwise.dur",fixture/"bitwise.durir",obj,fn]
            proof=json.loads(run(*args,exe=sys.executable))
            check(proof["status"]=="VERIFIED_LEAF" and proof["source_ir_match"] is True and
                  proof["checked_bytes"]==16 and proof["object_offset"]==offset and proof["proof_kind"]==kind and
                  proof["compiler_sha256"]==sha(data[BIN]) and proof["object_sha256"]==sha(object_bytes),f"source-bound IR6 {fn}")
            changed=bytearray(object_bytes); changed[offset]^=1; obj.write_bytes(changed)
            refused=json.loads(run(*args,exe=sys.executable,code=2))
            check(refused["status"]=="UNVERIFIED" and refused["source_ir_match"] is True and "proof_kind" not in refused and "checked_bytes" not in refused,f"Sentinel rejects modified IR6 {fn}")
        object_bytes=base64.b64decode((fixture/"bitwise-compose.macho.b64").read_bytes())
        check(sha(object_bytes)=="36f542dfe42d85f3ddd4437122eaed2dbcd6a58150f7d0e7d252514a071561c0","pinned IR6 composition object hash")
        obj=root/"bitwise-compose.o"
        for fn,offset,size in [("and_not",392,16),("or_not",468,16),("xor_not",512,16),("mix_three",424,24),("nand_bits",448,20),("simplify",484,12),("twice_not",496,16)]:
            obj.write_bytes(object_bytes)
            args=[checker,"--dur",cli,fixture/"bitwise-compose.dur",fixture/"bitwise-compose.durir",obj,fn]
            proof=json.loads(run(*args,exe=sys.executable))
            check(proof["status"]=="VERIFIED_LEAF" and proof["source_ir_match"] is True and proof["profile"]=="dur3-leaf-bitwise-truthtable-macho-arm64-v1" and proof["proof_kind"]=="bitwise-truth-table" and proof["checked_bytes"]==size and proof["object_offset"]==offset and proof["compiler_sha256"]==sha(data[BIN]) and proof["object_sha256"]==sha(object_bytes),f"source-bound IR6 composition {fn}")
            changed=bytearray(object_bytes);changed[offset+size-4]^=1;obj.write_bytes(changed)  # corrupt final RET
            refused=json.loads(run(*args,exe=sys.executable,code=2))
            check(refused["status"]=="UNVERIFIED" and refused["source_ir_match"] is True and "proof_kind" not in refused and "checked_bytes" not in refused,f"Sentinel rejects modified IR6 composition {fn}")
        object_bytes=base64.b64decode((fixture/"shifts.macho.b64").read_bytes())
        check(sha(object_bytes)=="31b5f413bec4533ccef98c259f57a3f38fcc2f9a6b7f664441e28cb7520ecb13","pinned IR7 direct shift object hash")
        obj=root/"shifts.o"
        for fn,offset,size,kind in [("left_shift",392,44,"checked-shl"),("right_shift",452,36,"checked-shr")]:
            obj.write_bytes(object_bytes)
            args=[checker,"--dur",cli,fixture/"shifts.dur",fixture/"shifts.durir",obj,fn]
            proof=json.loads(run(*args,exe=sys.executable))
            check(proof["status"]=="VERIFIED_LEAF" and proof["source_ir_match"] is True and proof["profile"]=="dur3-leaf-checked-shift-macho-arm64-v1" and proof["checked_bytes"]==size and proof["object_offset"]==offset and proof["proof_kind"]==kind and proof["compiler_sha256"]==sha(data[BIN]) and proof["object_sha256"]==sha(object_bytes),f"source-bound IR7 {fn}")
            changed=bytearray(object_bytes);changed[offset]^=1;obj.write_bytes(changed)
            refused=json.loads(run(*args,exe=sys.executable,code=2))
            check(refused["status"]=="UNVERIFIED" and refused["source_ir_match"] is True and "proof_kind" not in refused and "checked_bytes" not in refused,f"Sentinel rejects modified IR7 {fn}")
        inventory=root/SENTINEL/"verify_inventory.py"
        obj.write_bytes(object_bytes)
        args=[inventory,"--dur",cli,fixture/"shifts.dur",fixture/"shifts.durir",obj]
        partial=json.loads(run(*args,exe=sys.executable,code=2))
        check(partial["status"]=="PARTIALLY_VERIFIED" and partial["counts"]=={"total":3,"verified":2,"unverified":1} and partial["source_ir_match"] is True,"inventory honest mixed shift coverage")
        changed=bytearray(object_bytes);changed[392]^=1;obj.write_bytes(changed)
        partial=json.loads(run(*args,exe=sys.executable,code=2))
        check(partial["status"]=="PARTIALLY_VERIFIED" and partial["counts"]=={"total":3,"verified":1,"unverified":2},"inventory refuses altered leaf")
        l4=root/SENTINEL/"verify_ir_equivalence.py"
        before=root/"l4-before.dur";after=root/"l4-after.dur"
        before.write_bytes(b"int f(int x,int y){return 0+(x/y)*1;} int main(){return 0;}\n")
        after.write_bytes(b"int f(int x,int y){return x/y;} int main(){return 0;}\n")
        left=root/"before.durir";right=root/"after.durir"
        left.write_bytes(run("ir",before));right.write_bytes(run("ir",after))
        report=json.loads(run(l4,left,right,"f","--dur",cli,"--before-source",before,"--after-source",after,exe=sys.executable))
        check(report["status"]=="VERIFIED_EQUIVALENT" and report["source_replay_match"] is True,"L4 actual source replay and neutral identity")
        after.write_bytes(b"int f(int x,int y){return 0;} int main(){return 0;}\n")
        right.write_bytes(run("ir",after))
        report=json.loads(run(l4,left,right,"f","--dur",cli,"--before-source",before,"--after-source",after,exe=sys.executable,code=2))
        check(report["status"]=="UNKNOWN" and "proof_kind" not in report,"L4 refuses removed arithmetic trap")
        before.write_bytes(b"int f(int x){return x+(3*7-21);} int main(){return 0;}")
        after.write_bytes(b"int f(int x){return x;} int main(){return 0;}")
        left.write_bytes(run("typed","ir",before));right.write_bytes(run("typed","ir",after))
        report=json.loads(run(l4,left,right,"f","--checked-constants","--dur",cli,"--before-source",before,"--after-source",after,exe=sys.executable))
        check(report["status"]=="VERIFIED_EQUIVALENT" and report["profile"]=="dur3-l4-ir8-checked-constants-v3" and report["source_replay_match"] is True,"typed L4 checked constant proof with replay")
        before.write_bytes(b"int f(int x){return x+((1/0)*0);} int main(){return 0;}")
        left.write_bytes(run("typed","ir",before))
        report=json.loads(run(l4,left,right,"f","--checked-constants",exe=sys.executable,code=2))
        check(report["status"]=="UNKNOWN" and "proof_kind" not in report,"typed L4 refuses erased constant trap")
        typed_machine=root/SENTINEL/"sentinel_typed_i64.py"
        machine_bytes=base64.b64decode((fixture/"typed-i64-leaves.macho.b64").read_bytes())
        check(sha(machine_bytes)=="69e7229ede0112f6fb86c917b46ac2dc6d35d281459c74894ef1a31e6d0ecde9","pinned typed IR8 i64 object digest")
        machine=root/"typed-leaves.o"
        for symbol,offset,sz in [("add",392,28),("andbits",420,16),("arg0",436,16),("arg1",452,12),("constant",464,20),("main",484,16),("neg",500,28),("notbits",528,16),("orbits",544,16),("sub",560,28),("xorbits",588,16)]:
            machine.write_bytes(machine_bytes)
            args=[typed_machine,fixture/"typed-i64-leaves.durir",machine,symbol,"--source",fixture/"typed-i64-leaves.dur","--dur",cli]
            proof=json.loads(run(*args,exe=sys.executable))
            check(proof["status"]=="VERIFIED_LEAF" and proof["source_ir_match"] is True and proof["symbol"]=="_dur8_"+symbol and proof["object_offset"]==offset and proof["checked_bytes"]==sz and proof["object_sha256"]==sha(machine_bytes) and proof["compiler_sha256"]==sha(data[BIN]),f"typed IR8 i64 machine leaf {symbol}")
            mutant=bytearray(machine_bytes);mutant[offset]^=1;machine.write_bytes(mutant)
            refused=json.loads(run(*args,exe=sys.executable,code=2))
            check(refused["status"]=="UNVERIFIED" and refused["source_ir_match"] is True and "proof_kind" not in refused,f"typed IR8 changed machine leaf {symbol} refused")
        typed_elf=root/SENTINEL/"sentinel_typed_i64_elf.py"
        elf_bytes=base64.b64decode((fixture/"typed-i64-leaves.elf.b64").read_bytes())
        check(sha(elf_bytes)=="03c756b17050c464d678ceabf562216ea010f2115f29b9e8ef606714edb62416","pinned typed IR8 ELF object digest")
        elf=root/"typed-leaves-elf.o"
        for symbol,offset,sz in [("add",64,17),("andbits",96,9),("arg0",112,6),("arg1",128,6),("constant",144,10),("main",160,10),("neg",176,17),("notbits",208,9),("orbits",224,9),("sub",240,17),("xorbits",272,9)]:
            elf.write_bytes(elf_bytes)
            args=[typed_elf,fixture/"typed-i64-leaves.durir",elf,symbol,"--source",fixture/"typed-i64-leaves.dur","--dur",cli]
            proof=json.loads(run(*args,exe=sys.executable))
            check(proof["status"]=="VERIFIED_LEAF" and proof["source_ir_match"] is True and proof["symbol"]=="dur8_"+symbol and proof["object_offset"]==offset and proof["checked_bytes"]==sz and proof["object_sha256"]==sha(elf_bytes) and proof["compiler_sha256"]==sha(data[BIN]),f"typed IR8 i64 ELF leaf {symbol}")
            mutant=bytearray(elf_bytes);mutant[offset]^=1;elf.write_bytes(mutant)
            refused=json.loads(run(*args,exe=sys.executable,code=2))
            check(refused["status"]=="UNVERIFIED" and refused["source_ir_match"] is True and "proof_kind" not in refused,f"typed IR8 changed ELF leaf {symbol} refused")
        checked_machine=root/SENTINEL/"sentinel_typed_i64_checked.py"
        targets=[("arm64-macos","macho","ae22a20c7a3ffe045b11b88a7d6031b1f71974a6da66196744ff67f523ca21d4",[("leftshift",392,44),("main",436,16),("product",452,36),("quotient",488,48),("remainder",536,52),("rightshift",588,36)]),("x86_64-linux","elf","b35f1d4ac98b13e5b5100ac56de51b09512a60896f891701b2b1f75112f78fd1",[("leftshift",64,38),("main",112,10),("product",128,18),("quotient",160,57),("remainder",224,57),("rightshift",288,23)])]
        for target,suffix,expected,leaves in targets:
            objbytes=base64.b64decode((fixture/f"typed-i64-checked.{suffix}.b64").read_bytes())
            check(sha(objbytes)==expected,f"pinned checked typed IR8 {target} object digest")
            obj=root/f"typed-checked-{suffix}.o"
            for symbol,offset,sz in leaves:
                obj.write_bytes(objbytes)
                args=[checked_machine,fixture/"typed-i64-checked.durir",obj,symbol,"--target",target,"--source",fixture/"typed-i64-checked.dur","--dur",cli]
                proof=json.loads(run(*args,exe=sys.executable))
                check(proof["status"]=="VERIFIED_LEAF" and proof["source_ir_match"] is True and proof["object_offset"]==offset and proof["checked_bytes"]==sz and proof["object_sha256"]==expected and proof["compiler_sha256"]==sha(data[BIN]),f"typed IR8 checked leaf {target} {symbol}")
                mutant=bytearray(objbytes);mutant[offset]^=1;obj.write_bytes(mutant)
                refused=json.loads(run(*args,exe=sys.executable,code=2))
                check(refused["status"]=="UNVERIFIED" and refused["source_ir_match"] is True and "proof_kind" not in refused,f"typed IR8 checked changed leaf {target} {symbol} refused")
        locals_checker=root/SENTINEL/"verify_typed_i64_locals.py"
        locargs=[locals_checker,fixture/"typed-locals-before.durir",fixture/"typed-locals-after.durir","f","--dur",cli,"--before-source",fixture/"typed-locals-before.dur","--after-source",fixture/"typed-locals-after.dur"]
        proof=json.loads(run(*locargs,exe=sys.executable))
        check(proof["status"]=="VERIFIED_EQUIVALENT" and proof["source_replay_match"] is True and proof["bindings"]==4 and proof["before_operations"]==26 and proof["after_operations"]==16,"typed L4 eager local sequence positive")
        locargs[-1]=fixture/"typed-locals-before.dur"
        refused=json.loads(run(*locargs,exe=sys.executable,code=2))
        check(refused["status"]=="UNKNOWN" and refused["source_replay_match"] is False,"typed L4 local mismatched source refusal")
        smt_checker=root/SENTINEL/"verify_typed_i64_smt.py"
        smt_before=fixture/"typed-smt-before.durir";smt_after=fixture/"typed-smt-equivalent.durir"
        report=json.loads(run(smt_checker,smt_before,smt_after,"--function","f","--z3-library",root/"missing-z3.so","--dur",cli,exe=sys.executable,code=2))
        check(report["status"]=="UNKNOWN" and "kind" not in report,"typed SMT missing solver fails closed")
        z3=Path("/usr/lib/x86_64-linux-gnu/libz3.so.4")
        # No solver shipped. Run actual solver only on the explicit documented
        # Linux x64 pin; other hosts have only the failure boundary check.
        if platform.system()=="Linux" and platform.machine()=="x86_64" and z3.is_file() and sha(z3.read_bytes())=="7accc397d4ac387468b09489bdaff9d82bfac4ca6a7e339b8fbb2167edf9c1c0":
            report=json.loads(run(smt_checker,smt_before,smt_after,"--function","f","--z3-library",z3,"--dur",cli,"--timeout-ms","5000",exe=sys.executable))
            check(report["status"]=="SOLVER_UNSAT_EQUIVALENT","typed SMT solver-relative UNSAT")
            report=json.loads(run(smt_checker,smt_before,fixture/"typed-smt-mutant.durir","--function","f","--z3-library",z3,"--dur",cli,"--timeout-ms","5000",exe=sys.executable,code=3))
            check(report["status"]=="CHECKED_COUNTEREXAMPLE" and report["before"]!=report["after"],"typed SMT VM-checked counterexample")
        bool_checker=root/SENTINEL/"verify_typed_boolean_equivalence.py"
        before.write_bytes(b"bool proof(bool a,bool b){return !(a==b);} int main(){return 0;}\n")
        after.write_bytes(b"bool proof(bool a,bool b){return a!=b;} int main(){return 0;}\n")
        left.write_bytes(run("typed","ir",before));right.write_bytes(run("typed","ir",after))
        r=json.loads(run(bool_checker,left,right,"proof",exe=sys.executable))
        check(r["status"]=="VERIFIED" and r["checked_inputs"]==4,"typed L4 finite Bool proof")
        after.write_bytes(b"bool proof(bool a,bool b){return a==b;} int main(){return 0;}\n")
        right.write_bytes(run("typed","ir",after))
        r=json.loads(run(bool_checker,left,right,"proof",exe=sys.executable,code=2))
        check(r["status"]=="FAILED" and r["counterexample"]["before"]!=r["counterexample"]["after"],"typed L4 witnessed inequivalence")
        shield=json.loads(run("shield",source))
        check(shield["max_fuel"]>=json.loads(run("run",source))["fuel_used"],"Shield static bound")
    return n


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--archive",required=True,type=Path)
    p.add_argument("--platform",required=True,choices=["macOS-arm64","Linux-x64"])
    p.add_argument("--commit",required=True)
    p.add_argument("--checksum",type=Path)
    opt=p.parse_args()
    try:
        data=inspect(opt.archive,opt.platform,opt.commit,opt.checksum)
        checks=smoke(data,opt.platform)
    except (ValueError,OSError,zipfile.BadZipFile,subprocess.SubprocessError,KeyError,TypeError) as e:
        print(f"package verification failed: {e}",file=sys.stderr)
        return 1
    print(json.dumps({"result":"passed","platform":opt.platform,"commit":opt.commit,
                      "members":len(data)+1,"smoke_checks":checks,"native_host":True,
                      "scope":"package integrity and shipped profile smoke; no machine certification"},sort_keys=True))
    return 0

if __name__=="__main__":
    sys.exit(main())
