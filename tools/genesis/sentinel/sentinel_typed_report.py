#!/usr/bin/env python3
"""Unified scoped Sentinel receipt; checks pinned compiler and data-only object."""
import argparse
import importlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

import sentinel
import verify_source
import verify_typed_i64_smt as bounded

PROFILE="dur3-sentinel-typed-report-v1"
SCOPES={
    "L1":"Trusted pinned compiler accepted exactly this source/IR; not independent frontend proof.",
    "L2":"Borrow checking and full lifetime/memory proof not provided by this driver.",
    "L3":"Function contracts and logical proof not requested; no proof.",
    "L4":"IR translation-equivalence proof not requested; no proof.",
    "L5":"Selected complete machine symbol only, relative to checker profile and ABI assumptions; not whole-program proof.",
    "shield":"Pinned compiler static pure-scalar resource/effect envelope; not OS isolation or L2 proof.",
}
PROFILES={
    "x86-i64-checked-affine":"sentinel_typed_checked_affine_elf",
    "x86-i64-checked-neg":"sentinel_typed_checked_neg_elf",
    "x86-i64-checked-cond":"sentinel_typed_checked_cond_elf",
    "x86-i64-checked-divarith":"sentinel_typed_checked_divarith_elf",
    "arm64-i64-checked-divarith":"sentinel_typed_checked_divarith_macho",
    "x86-i64-checked-remshift":"sentinel_typed_checked_remshift_elf",
    "arm64-i64-checked-remshift":"sentinel_typed_checked_remshift_macho",
    "x86-i64-checked-divshift":"sentinel_typed_checked_divshift_elf",
    "arm64-i64-checked-divshift":"sentinel_typed_checked_divshift_macho",
    "x86-i64-checked-negshift":"sentinel_typed_checked_negshift_elf",
    "arm64-i64-checked-negshift":"sentinel_typed_checked_negshift_macho",
    "x86-i64-checked-mulshift":"sentinel_typed_checked_mulshift_elf",
    "arm64-i64-checked-mulshift":"sentinel_typed_checked_mulshift_macho",
    "x86-i64-checked-bitshift":"sentinel_typed_checked_bitshift_elf",
    "arm64-i64-checked-bitshift":"sentinel_typed_checked_bitshift_macho",
    "x86-i64-checked-shift-sub":"sentinel_typed_checked_shift_sub_elf",
    "arm64-i64-checked-shift-sub":"sentinel_typed_checked_shift_sub_macho",
    "x86-i64-checked-shift-comp":"sentinel_typed_checked_shift_comp_elf",
    "arm64-i64-checked-shift-comp":"sentinel_typed_checked_shift_comp_macho",
    "arm64-i64-checked-cond":"sentinel_typed_checked_cond_macho",
    "arm64-i64-checked-neg":"sentinel_typed_checked_neg_macho",
    "arm64-i64-checked-affine":"sentinel_typed_checked_affine_macho",
    "x86-i64-checked-four":"sentinel_typed_checked_four_elf",
    "arm64-i64-checked-four":"sentinel_typed_checked_four_macho",
    "x86-i64-mul-composition":"sentinel_typed_mul_composition_elf",
    "arm64-i64-mul-composition":"sentinel_typed_mul_composition_macho",
    "x86-i64-checked-composition":"sentinel_typed_checked_composition_elf",
    "arm64-i64-checked-composition":"sentinel_typed_checked_composition_macho",
    "x86-i64-bitwise-tri":"sentinel_typed_bitwise_tri_elf",
    "arm64-i64-bitwise-tri":"sentinel_typed_bitwise_tri_macho",
    "x86-i64-bitwise-composition":"sentinel_typed_bitwise_composition_elf",
    "arm64-i64-bitwise-composition":"sentinel_typed_bitwise_composition_macho",
    "x86-i64-zero-descending-select":"sentinel_typed_zero_descending_select_elf",
    "arm64-i64-zero-descending-select":"sentinel_typed_zero_descending_select_macho",
    "x86-i64-constant-select":"sentinel_typed_constant_select_elf",
    "arm64-i64-constant-select":"sentinel_typed_constant_select_macho",
    "x86-i64-ordered-select":"sentinel_typed_ordered_select_elf",
    "arm64-i64-ordered-select":"sentinel_typed_ordered_select_macho",
    "x86-i64-compare":"sentinel_typed_bool_cmp_elf",
    "arm64-i64-compare":"sentinel_typed_bool_cmp_macho",
    "x86-bool-abi":"sentinel_typed_bool_abi_elf",
    "arm64-bool-abi":"sentinel_typed_bool_abi_macho",
}
HEX=re.compile(r"[0-9a-f]{64}")
CHECK=re.compile(rb"OK DURIR 8 i64-bool-checked \(([1-9][0-9]{0,2}) functions; no machine certification\)\n")


def receipt():
    report={"profile":PROFILE,"certified":False,"certificate":None,
            "levels":{n:{"status":"UNSUPPORTED","scope":scope} for n,scope in SCOPES.items() if n!="shield"},
            "shield":{"status":"UNKNOWN","scope":SCOPES["shield"]}}
    for level in ("L1","L5"): report["levels"][level]["status"]="UNKNOWN"
    return report


def run_tool(tool,path,cmd,env):
    return bounded.bounded_run([str(tool),"typed",cmd[0],str(path),*cmd[1:]],10,cwd=tool.parent,env=env)


def result(target,status,**data):
    target.update(status=status,**data)


def mark_failure(target,code,out,stage):
    if code==1 and out.startswith(b"DUR Genesis: "):
        result(target,"FAILED",reason=f"Pinned compiler rejected {stage}",diagnostic=out.decode("utf-8","replace").strip()[:1024])
    else:
        result(target,"UNKNOWN",reason=f"Compiler failed or returned unrecognized diagnostic ({code})")


def validate_shield(raw,name,budget):
    v=json.loads(raw)
    sentinel.require(isinstance(v,dict) and set(v)=={"profile","scope","function","effects","capabilities","max_fuel","max_call_depth","max_frame_stack","max_frame_locals","budget"},"unexpected Shield fields")
    sentinel.require(v["profile"]=="genesis-typed-shield-v1" and v["scope"]=="admitted pure typed scalar IR; not OS isolation"
                     and v["function"]==name and v["effects"]==[] and v["capabilities"]==[],"unexpected Shield scope")
    sentinel.require(type(v["budget"]) is int and v["budget"]==budget,"Shield budget mismatch")
    for k in ("max_fuel","max_call_depth","max_frame_stack","max_frame_locals"):
        sentinel.require(type(v[k]) is int and 0<=v[k]<=65536,"invalid Shield resource bound")
    sentinel.require(0<v["max_fuel"]<=budget and v["max_call_depth"]>0,"invalid fuel/depth")
    return v


def inspect_report(input_path,*,compiler=None,compiler_sha256=None,function="main",budget=65536,
                   object_path=None,machine_profile=None):
    """Only supplied trusted compiler snapshot may run; an object is data exclusively."""
    report=receipt();l1=report["levels"]["L1"];l5=report["levels"]["L5"];shield=report["shield"]
    report["function"]=function
    if machine_profile is None: result(l5,"UNSUPPORTED",reason="No machine profile selected")
    elif machine_profile not in PROFILES: result(l5,"UNSUPPORTED",reason="Unknown machine profile")
    elif object_path is None: result(l5,"UNKNOWN",reason="Selected profile requires an object")
    else: l5["requested_profile"]=machine_profile
    try:
        p=Path(input_path);suffix=p.suffix
        sentinel.require(suffix in (".dur",".durir"),"unsupported input extension")
        raw=sentinel.read_bounded(p,sentinel.MAX_SOURCE if suffix==".dur" else sentinel.MAX_IR,"input")
        report.update(input_kind="source" if suffix==".dur" else "canonical-ir",input_sha256=verify_source.digest(raw))
        obj=None
        if object_path is not None:
            try:
                obj=sentinel.read_bounded(Path(object_path),sentinel.MAX_OBJECT,"machine object")
                report["object_sha256"]=verify_source.digest(obj)
            except (sentinel.Unknown,OSError,TypeError,ValueError) as err:
                if machine_profile in PROFILES:
                    result(l5,"UNKNOWN",reason="Machine object unavailable: "+str(err)[:160])
        sentinel.require(isinstance(function,str) and sentinel.ir5_name_ok(function,True),"invalid selected function")
        sentinel.require(type(budget) is int and 1<=budget<=65536,"invalid budget")
        sentinel.require(compiler is not None and isinstance(compiler_sha256,str) and HEX.fullmatch(compiler_sha256),"explicit trusted compiler path and SHA-256 required")
        tool=Path(compiler)
        sentinel.require(os.access(tool,os.X_OK),"trusted compiler unavailable or not executable")
        snapshot=sentinel.read_bounded(tool,verify_source.COMPILER_LIMIT,"trusted compiler")
        report["compiler_sha256"]=verify_source.digest(snapshot)
        sentinel.require(report["compiler_sha256"]==compiler_sha256,"compiler pin mismatch; not executed")
    except (sentinel.Unknown,OSError,TypeError,ValueError) as err:
        report["reason"]=str(err)[:256];return report
    try:
        with tempfile.TemporaryDirectory(prefix="dur-typed-report-") as directory:
            root=Path(directory); tool=root/"dur-genesis";tool.write_bytes(snapshot);tool.chmod(0o500)
            inp=root/("input"+suffix);inp.write_bytes(raw);inp.chmod(0o400)
            env={"PATH":os.defpath,"HOME":directory,"TMPDIR":directory,"LANG":"C","LC_ALL":"C","TZ":"UTC"}
            code,out=run_tool(tool,inp,("check",),env)
            if code!=0:
                mark_failure(l1,code,out,"typed input");return report
            match=CHECK.fullmatch(out)
            if not match:
                result(l1,"UNKNOWN",reason="Unrecognized typed check receipt");return report
            result(l1,"VERIFIED",kind="pinned-compiler-admission",functions=int(match[1]))
            if suffix==".dur":
                try:
                    ir=verify_source.lower_snapshot(snapshot,raw,typed=True)
                except (sentinel.Unknown,OSError,subprocess.SubprocessError) as err:
                    result(l1,"UNKNOWN",reason="Accepted source but canonical IR replay failed: "+str(err)[:160]);return report
            else: ir=raw
            report["ir_sha256"]=verify_source.digest(ir)
            canon=root/"snapshot.durir";canon.write_bytes(ir);canon.chmod(0o400)
            c,stdout=run_tool(tool,canon,("check",),env)
            if c!=0 or CHECK.fullmatch(stdout) is None or stdout!=out:
                result(l1,"UNKNOWN",reason="Canonical IR replay admission disagrees");return report
            try:
                c,stdout=run_tool(tool,canon,("shield","--function",function,"--budget",str(budget)),env)
                if c!=0: mark_failure(shield,c,stdout,"static resource admission")
                else: result(shield,"VERIFIED",kind="pinned-static-envelope",envelope=validate_shield(stdout,function,budget))
            except (sentinel.Unknown,OSError,ValueError,TypeError,subprocess.SubprocessError) as err:
                result(shield,"UNKNOWN",reason=str(err)[:256])
            if machine_profile in PROFILES and obj is not None:
                try:
                    module=importlib.import_module(PROFILES[machine_profile])
                    module.parse_module(ir,function)
                except (ImportError,AttributeError) as err:
                    result(l5,"UNKNOWN",reason="Machine verifier unavailable: "+str(err)[:160])
                except (sentinel.Unknown,UnicodeError) as err:
                    result(l5,"UNSUPPORTED",reason="Admitted IR outside selected machine profile: "+str(err)[:160])
                else:
                    try:
                        machine=module.check(ir,obj,function)
                        sentinel.require(isinstance(machine,dict),"invalid machine receipt")
                        if machine.get("status")=="VERIFIED_LEAF":
                            sentinel.require(machine.get("ir_sha256")==report["ir_sha256"] and machine.get("object_sha256")==report["object_sha256"]
                                             and machine.get("profile")==module.PROFILE and machine.get("checked_bytes",0)>0,
                                             "machine receipt identity mismatch")
                            result(l5,"VERIFIED",kind="selected-exact-machine-leaf",receipt=machine)
                        elif machine.get("status")=="UNVERIFIED":
                            result(l5,"FAILED",reason="Admitted leaf failed exact machine-profile checks",receipt=machine)
                        else: result(l5,"UNKNOWN",reason="Unexpected machine receipt")
                    except (sentinel.Unknown,OSError,TypeError,ValueError,AttributeError,KeyError) as err:
                        result(l5,"UNKNOWN",reason=str(err)[:256])
    except (sentinel.Unknown,OSError,ValueError,TypeError,subprocess.SubprocessError) as err:
        report["reason"]=str(err)[:256]
    return report


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("input",type=Path);p.add_argument("--compiler",type=Path)
    p.add_argument("--compiler-sha256");p.add_argument("--function",default="main");p.add_argument("--budget",type=int,default=65536)
    p.add_argument("--object",type=Path);p.add_argument("--machine-profile")
    a=p.parse_args()
    r=inspect_report(a.input,compiler=a.compiler,compiler_sha256=a.compiler_sha256,function=a.function,budget=a.budget,
                     object_path=a.object,machine_profile=a.machine_profile)
    print(json.dumps(r,sort_keys=True))
    # No exit can represent whole-program proof. Exit 0 means only requested checks passed.
    levels=r["levels"];keys=[levels["L1"]["status"],r["shield"]["status"]]
    if a.machine_profile is not None:keys.append(levels["L5"]["status"])
    return 3 if "FAILED" in keys else 0 if all(x=="VERIFIED" for x in keys) else 2

if __name__=="__main__":sys.exit(main())
