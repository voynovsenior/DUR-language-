#!/usr/bin/env python3
"""Verify then run a trusted, authorized Windows x64 Genesis CI package.

Checksums and the manifest are integrity records, NOT authentication. Never pass
an arbitrary downloaded archive: the native compiler will be executed. Only use
a trusted workflow build, with its expected source commit and checksum.
"""
import argparse
import ctypes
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
BIN = "bin/dur-genesis.exe"
BASE = "examples/genesis/"
PAYLOAD = {
    BIN,"LICENSE","THIRD_PARTY_NOTICES.txt","README.md","docs/GENESIS-QUICKSTART-RU.md",
    "docs/GENESIS-WINDOWS-PREVIEW-RU.md","tools/genesis/time_machine.py",
    BASE+"import/square.c", BASE+"import/square.rs", BASE+"import/mask.py",BASE+"import/literal_shift.rs",BASE+"import/literal_shift.py", BASE+"import/typed_bool.c", BASE+"import/typed_bool.rs", BASE+"import/typed_bool.py", BASE+"import/typed_bool.go", BASE+"import/typed_i64.py", BASE+"import/typed_i64.go", BASE+"import/typed_i64.c", BASE+"import/typed_i64.rs", BASE+"import/typed_static_ops.go", BASE+"import/typed_static_ops.rs", BASE+"import/typed_local_witness.rs", BASE+"import/typed_local_witness.go", BASE+"import/typed_local_witness.c", BASE+"import/typed_local_witness.py", BASE+"import/typed_tuple_local.py", BASE+"import/typed_rust_array.rs", BASE+"import/typed_rust_mutation.rs", BASE+"import/typed_go_mutation.go", BASE+"import/typed_rust_joins.rs",
    *(BASE+n+".dur" for n in ("bitwise_demo","branch_demo","calls_demo","divrem_demo","morph_demo","nested_demo","shift_demo","logical_demo","bool_demo","generic_demo","typed_demo","typed_lazy_demo","typed_generic_demo","typed_multi_generic_demo","typed_nested_generic_demo","typed_tuple_demo","typed_nested_tuple_demo","typed_record_demo","typed_array_demo","typed_mutation_demo","typed_join_demo","typed_range_demo","typed_sequential_join_demo","typed_enum_demo","typed_chain_contract")),
}
LIMIT = 136*1024*1024
MAX_BINARY = 128*1024*1024
MAX_TEXT = 2*1024*1024
SHA = re.compile(r"[0-9a-f]{40}")


def require(ok,msg):
    if not ok:
        raise ValueError(msg)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def unique_object(items):
    result={}
    for key,value in items:
        require(key not in result,f"duplicate JSON key {key}")
        result[key]=value
    return result


def verify_pe(data):
    """Bounded PE32+ structural check, not a signature or loader emulation."""
    require(64<=len(data)<=MAX_BINARY and data[:2]==b"MZ","not a DOS/PE header")
    pe=struct.unpack_from("<I",data,0x3c)[0]
    require(pe>=64 and pe+24<=len(data) and data[pe:pe+4]==b"PE\0\0","bad PE signature/offset")
    machine,count,_,_,_,optsize,flags=struct.unpack_from("<HHIIIHH",data,pe+4)
    require(machine==0x8664 and 0<count<=96 and 112<=optsize<=240 and flags&2 and not flags&0x2100,
            "not an x64 executable image")
    opt=pe+24
    table=opt+optsize
    require(table+40*count<=len(data),"truncated PE section table")
    require(struct.unpack_from("<H",data,opt)[0]==0x20b,"not a PE32+ optional header")
    entry=struct.unpack_from("<I",data,opt+16)[0]
    sectionalign,filealign=struct.unpack_from("<II",data,opt+32)
    imagesize,headers=struct.unpack_from("<II",data,opt+56)
    subsystem=struct.unpack_from("<H",data,opt+68)[0]
    directories=struct.unpack_from("<I",data,opt+108)[0]
    require(512<=filealign<=65536 and filealign&(filealign-1)==0 and
            sectionalign>=filealign and sectionalign&(sectionalign-1)==0 and
            headers<=entry<imagesize and table+40*count<=headers<=len(data) and
            headers%filealign==0 and imagesize%sectionalign==0 and
            directories<=16 and 112+directories*8==optsize and subsystem==3,
            "invalid console PE32+ executable header")
    executable_entry=False
    ranges=[]; raw_ranges=[]
    for i in range(count):
        off=table+40*i
        virtual,addr,rawsize,raw=struct.unpack_from("<IIII",data,off+8)
        attrs=struct.unpack_from("<I",data,off+36)[0]
        extent=max(virtual,rawsize)
        require(extent>0 and headers<=addr<imagesize and addr%sectionalign==0 and
                addr+extent<=imagesize,"invalid PE section virtual extent")
        ranges.append((addr,addr+extent))
        if rawsize:
            require(raw>=headers and raw%filealign==0 and rawsize%filealign==0 and
                    raw+rawsize<=len(data),"invalid PE section raw extent")
            raw_ranges.append((raw,raw+rawsize))
        if attrs&0x20000000 and attrs&0x20 and rawsize and addr<=entry<addr+min(virtual,rawsize):
            executable_entry=True
    for intervals in (ranges,raw_ranges):
        intervals.sort()
        require(all(a[1]<=b[0] for a,b in zip(intervals,intervals[1:])),"overlapping PE sections")
    require(executable_entry,"entry point outside file-backed executable section")


def trusted_inputs(payload):
    require(set(payload)==PAYLOAD,"unexpected package payload")
    for name in sorted(PAYLOAD-{BIN}):
        require((HERE/name).read_bytes()==payload[name],f"trusted checkout input differs: {name}")


def inspect(archive,commit,checksum):
    require(SHA.fullmatch(commit),"expected commit is not a full lowercase SHA")
    st=archive.lstat()
    require(stat.S_ISREG(st.st_mode) and st.st_size<=LIMIT,"archive is not a bounded regular file")
    with archive.open("rb") as f:
        snapshot=f.read(LIMIT+1)
    require(len(snapshot)==st.st_size,"archive changed while reading")
    st=checksum.lstat()
    require(stat.S_ISREG(st.st_mode) and st.st_size<=4096,"invalid checksum file")
    with checksum.open("rb") as f:
        wanted=f.read(4097)
    require(wanted==f"{sha(snapshot)}  {archive.name}\n".encode("ascii"),"archive checksum mismatch")
    with zipfile.ZipFile(io.BytesIO(snapshot)) as z:
        records=z.infolist()
        require(len(records)==len(PAYLOAD)+1,"wrong member count")
        names=set(); payload={}
        for rec in records:
            name=rec.filename
            require(rec.orig_filename==name and name in PAYLOAD|{"MANIFEST.json"} and name not in names,
                    f"unexpected, noncanonical or duplicate path: {name!r}")
            names.add(name)
            mode=(0o755 if name==BIN else 0o644)|stat.S_IFREG
            require(rec.create_system==3 and rec.external_attr>>16==mode and not rec.is_dir(),
                    f"wrong file type or permissions: {name}")
            require(rec.date_time==(1980,1,1,0,0,0),"unexpected ZIP timestamp")
            require(not (rec.flag_bits&1) and rec.compress_type==zipfile.ZIP_STORED,
                    "encrypted or compressed ZIP member")
            require(0<rec.file_size<=(MAX_BINARY if name==BIN else MAX_TEXT),"invalid member size")
            # zipfile verifies member CRC as the bounded stream reaches EOF.
            with z.open(rec) as stream:
                data=stream.read(rec.file_size+1)
            require(len(data)==rec.file_size,"ZIP member size mismatch")
            payload[name]=data
        require(names==PAYLOAD|{"MANIFEST.json"},"incomplete package")
    manifest=json.loads(payload.pop("MANIFEST.json"),object_pairs_hook=unique_object)
    require(isinstance(manifest,dict) and set(manifest)=={"schema","version","platform","commit","files"},
            "unexpected manifest fields")
    require((manifest["schema"],manifest["version"],manifest["platform"],manifest["commit"])==
            ("dur-genesis-package-v1","3.0.0-dev","Windows-x64",commit),"wrong manifest schema/version/platform/commit")
    require(isinstance(manifest["files"],dict) and set(manifest["files"])==PAYLOAD,"manifest inventory mismatch")
    for name,data in payload.items():
        rec=manifest["files"][name]
        require(isinstance(rec,dict) and set(rec)=={"size","sha256"} and type(rec["size"]) is int and
                rec["size"]==len(data) and rec["sha256"]==sha(data),f"manifest hash/size mismatch: {name}")
    verify_pe(payload[BIN])
    trusted_inputs(payload)
    return payload


def host_matches():
    if platform.system()!="Windows" or platform.machine().lower() not in ("amd64","x86_64") or struct.calcsize("P")!=8:
        return False
    # IsWow64Process2 distinguishes native x64 from an emulated x64 process.
    try:
        kernel=ctypes.WinDLL("kernel32",use_last_error=True)
        kernel.GetCurrentProcess.restype=ctypes.c_void_p
        probe=kernel.IsWow64Process2
        probe.argtypes=[ctypes.c_void_p,ctypes.POINTER(ctypes.c_ushort),ctypes.POINTER(ctypes.c_ushort)]
        probe.restype=ctypes.c_int
        process,native=ctypes.c_ushort(),ctypes.c_ushort()
        return bool(probe(kernel.GetCurrentProcess(),ctypes.byref(process),ctypes.byref(native)) and
                    process.value==0 and native.value==0x8664)
    except (AttributeError,OSError):
        return False


def smoke(payload,cc="clang",rustc="rustc"):
    trusted_inputs(payload)
    verify_pe(payload[BIN])
    require(host_matches(),"native Windows x64 host required; no emulated or cross-host smoke")
    with tempfile.TemporaryDirectory(prefix="genesis-package-") as td:
        root=Path(td)
        for name,value in payload.items():
            dest=root/name
            dest.parent.mkdir(parents=True,exist_ok=True)
            with dest.open("xb") as f:
                f.write(value)
        # Exact trusted verifier-side script, not a bundle-supplied arbitrary script.
        report_path=root/"native-smoke.json"
        result=subprocess.run([sys.executable,HERE/"tools/genesis/preview_smoke_windows.py",
                               "--dur",root/BIN,"--examples",root/BASE,
                               "--cc",cc,"--rustc",rustc,"--report",report_path],
                              cwd=root,capture_output=True,timeout=300)
        require(result.returncode==0,f"native smoke failed: {result.returncode} {result.stderr[-2000:]!r}")
        report=json.loads(report_path.read_bytes())
        require(report["passed"] is True and report["native_windows"] is True and
                report["host_dev_test"] is False and report["binary_sha256"]==sha(payload[BIN]) and
                type(report["checks"]) is int and report["checks"]>0,
                "native smoke report status or binary hash mismatch")
        return report


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive",required=True,type=Path)
    parser.add_argument("--commit",required=True)
    parser.add_argument("--checksum",required=True,type=Path)
    parser.add_argument("--cc",default="clang")
    parser.add_argument("--rustc",default="rustc")
    args=parser.parse_args()
    try:
        payload=inspect(args.archive,args.commit,args.checksum)
        report=smoke(payload,args.cc,args.rustc)
    except (ValueError,OSError,zipfile.BadZipFile,subprocess.SubprocessError,KeyError,TypeError) as e:
        print(f"Windows package verification failed: {e}",file=sys.stderr)
        return 1
    print(json.dumps({"result":"passed","commit":args.commit,"platform":"Windows-x64",
                      "members":len(payload)+1,"native_host":True,"smoke":report,
                      "scope":"package integrity and native preview smoke; no Sentinel or installer certification"},sort_keys=True))
    return 0


if __name__=="__main__":
    sys.exit(main())
