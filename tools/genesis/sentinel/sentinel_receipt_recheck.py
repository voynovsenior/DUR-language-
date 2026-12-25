#!/usr/bin/env python3
"""Replay scoped Sentinel receipt using caller-authorized explicit inputs and pins."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import sentinel
import sentinel_typed_report as typed
import sentinel_typed_l4_report as l4
import sentinel_typed_precondition as conditional
import sentinel_module_contract as module
import sentinel_module_equivalence as module_equiv

PROFILE="dur3-sentinel-receipt-recheck-v1"
SCOPE=("Recompute exact scoped Sentinel report with independently provided trusted compiler pin, "
       "inputs, solver and requested profiles; compare all receipt fields. Not proof certificate, "
       "signature verification, new program proof or authenticity of receipt origin.")
MAX_RECEIPT=262144
require=sentinel.require
CONDITIONAL_MODES={"conditional-contract":"contract","conditional-equiv":"equiv"}
MODULE_MODES=("module-contract","module-equiv")

def digest(data):
    return hashlib.sha256(data).hexdigest()

def distinct_pairs(pairs):
    out={}
    for k,v in pairs:
        require(k not in out,"duplicate JSON key")
        out[k]=v
    return out

def reject_constant(_):
    raise sentinel.Unknown("nonstandard JSON number")

def parse_receipt(raw):
    require(isinstance(raw,bytes) and 0<len(raw)<=MAX_RECEIPT,"receipt size bound")
    doc=json.loads(raw.decode("utf-8"),object_pairs_hook=distinct_pairs,parse_constant=reject_constant)
    require(isinstance(doc,dict),"receipt root must be object")
    require(doc.get("profile") in (typed.PROFILE,l4.PROFILE,conditional.REPORT,module.PROFILE,module_equiv.PROFILE),"unknown receipt profile")
    require(doc.get("certified") is False and "certificate" in doc and doc["certificate"] is None,
            "receipt falsely claims certification or lacks explicit scope")
    # Canonicalization rejects nonfinite floats (including parsing 1e999).
    canonical(doc)
    return doc

def canonical(doc):
    return json.dumps(doc,sort_keys=True,ensure_ascii=True,allow_nan=False,separators=(",",":")).encode("ascii")

def module_coverage(report,compiler_sha256,mode="module-contract"):
    # Check recomputed coverage and authority, not metadata from alleged receipt.
    statuses=("VERIFIED","FAILED","UNKNOWN","UNSUPPORTED")
    coverage=report.get("coverage");rows=report.get("functions");inventory=report.get("inventory",[])
    require(type(coverage) is dict and set(coverage)==set(statuses)|{"total","not_run"} and
            all(type(v) is int and v>=0 for v in coverage.values()),"invalid module coverage counts")
    require(type(inventory) is list and all(type(n) is str and sentinel.ir5_name_ok(n,True) for n in inventory) and
            inventory==sorted(set(inventory)) and len(inventory)<=module.calls.MAX_FUNCTIONS+1 and
            type(rows) is list and coverage["total"]==len(inventory) and coverage["not_run"]==len(inventory)-len(rows),
            "invalid module inventory or incomplete count")
    require(report.get("status") in statuses,"invalid module status")
    require(mode in MODULE_MODES,"unknown module receipt mode")
    level="L3" if mode=="module-contract" else "L4";domain_key="contract_sha256" if mode=="module-contract" else "domain_sha256"
    counts=dict.fromkeys(statuses,0);requested={level+".module":report["status"]}
    for index,row in enumerate(rows):
        require(type(row) is dict and index<len(inventory) and row.get("function")==inventory[index] and row.get("status") in statuses,
                "invalid module function row")
        st=row["status"];counts[st]+=1;requested[level+".function:"+row["function"]]=st
        if st in ("VERIFIED","FAILED"):
            require(row.get("precondition_status")=="sat" and row.get("z3_sha256")==module.pin.Z3_SHA256 and
                    row.get("z3_version")==module.pin.Z3_VERSION and type(row.get("query_sha256")) is str and
                    typed.HEX.fullmatch(row["query_sha256"]) and type(row.get(domain_key)) is str and
                    typed.HEX.fullmatch(row[domain_key]),"module function proof authority inconclusive")
            require(report.get("z3_sha256")==module.pin.Z3_SHA256 and report.get("z3_version")==module.pin.Z3_VERSION,
                    "module solver authority inconclusive")
            if mode=="module-equiv":
                ts,rt=row.get("argument_types"),row.get("return_type")
                require(type(ts) is list and len(ts)<=module.pin.MAX_ARGS and all(t in ("i64","bool") for t in ts) and
                        rt in ("i64","bool"),"invalid module equivalence signature")
                cs,witness,domain,relations=module_equiv.spec_parse(canonical(row.get("domain")),ts,rt)
                require(digest(domain)==row[domain_key] and row.get("precondition_witness")==conditional.serial_values(witness),
                        "module equivalence domain/witness identity mismatch")
            if st=="FAILED":
                require(row.get("vm_sha256")==compiler_sha256,"module counterexample VM authority inconclusive")
                if mode=="module-equiv":
                    v=row.get("violation")
                    require(row.get("kind")=="counterexample-replayed-on-both-pinned-original-VMs" and type(v) is dict and
                            set(v)=={"before","after"} and all(type(x) is list and len(x)==2 and x[0] in ("returned","trapped") for x in v.values()) and
                            v["before"]!=v["after"],"both original VM outcomes required")
                    args=row.get("args")
                    require(type(args) is list and len(args)==len(ts),"module equivalence witness arity")
                    values=[conditional.number(x) if t=="i64" else x for x,t in zip(args,ts)]
                    require(all(conditional.satisfying(x,t,c) for x,t,c in zip(values,ts,cs)) and
                            conditional.relations_satisfying(values,relations),"module equivalence witness outside domain")
                    for kind,value in v.values():
                        if kind=="trapped":
                            require(type(value) is str and value in conditional.TRAP_CODES,"unknown arithmetic trap category")
                        elif rt=="i64":conditional.number(value)
                        else:require(type(value) is bool,"invalid Bool outcome")
    require(all(counts[k]==coverage[k] for k in statuses),"module coverage count mismatch")
    complete=coverage["total"]>0 and coverage["not_run"]==0 and counts["UNKNOWN"]==0 and counts["UNSUPPORTED"]==0
    if complete:
        require(report["status"]==("FAILED" if counts["FAILED"] else "VERIFIED"),"module aggregate status mismatch")
        require(report.get("actual_z3_sha256")==module.pin.Z3_SHA256,"module actual solver identity inconclusive")
    else:
        require(report["status"]!="VERIFIED","incomplete module falsely reports complete verification")
    return requested,complete

def summarize_requested(report,mode,machine_profile):
    if mode in MODULE_MODES:
        return module_coverage(report,report.get("compiler_sha256"),mode)[0]
    if mode in CONDITIONAL_MODES:
        expected="L3" if mode=="conditional-contract" else "L4"
        require(report.get("level")==expected,"unexpected conditional proof level")
        statuses={expected:report["status"]}
    else:
        statuses={"L1":report["levels"]["L1"]["status"],"Shield":report["shield"]["status"]}
        if mode=="l4": statuses["L4"]=report["levels"]["L4"]["status"]
        if machine_profile is not None: statuses["L5"]=report["levels"]["L5"]["status"]
    require(all(v in ("VERIFIED","FAILED","UNKNOWN","UNSUPPORTED") for v in statuses.values()),"unexpected requested status")
    return statuses

def recheck(receipt_path,before,*,mode,compiler=None,compiler_sha256=None,function="main",budget=65536,
            after=None,z3_library=None,l4_profile=None,timeout=2000,object_path=None,machine_profile=None,spec_path=None,manifest_path=None):
    report={"profile":PROFILE,"scope":SCOPE,"status":"UNKNOWN","certified":False,"certificate":None}
    try:
        # Receipt is always data; paths, pins, profile names and execution
        # options are supplied separately and never sourced from its fields.
        raw=sentinel.read_bounded(Path(receipt_path),MAX_RECEIPT,"receipt")
        report["receipt_bytes_sha256"]=digest(raw)
        alleged=parse_receipt(raw);normalized=canonical(alleged)
        report["receipt_canonical_sha256"]=digest(normalized)
        require(len(normalized)<=MAX_RECEIPT,"canonical receipt exceeds size bound")
        require(mode in ("typed","l4") or mode in MODULE_MODES or mode in CONDITIONAL_MODES,"explicit recheck mode required")
        expected=typed.PROFILE if mode=="typed" else l4.PROFILE if mode=="l4" else module.PROFILE if mode=="module-contract" else module_equiv.PROFILE if mode=="module-equiv" else conditional.REPORT
        require(alleged["profile"]==expected,"receipt mode mismatch")
        require(mode in MODULE_MODES or manifest_path is None,"manifest requires explicit module mode")
        if mode in MODULE_MODES:
            require(manifest_path is not None and z3_library is not None,"module recheck requires explicit manifest and solver paths")
            require((after is not None)==(mode=="module-equiv"),"wrong module input count")
            require(spec_path is None and l4_profile is None and object_path is None and machine_profile is None and
                    budget==65536 and function=="main","function-only or legacy parameters incompatible with module replay")
        elif mode=="typed":
            require(after is None and l4_profile is None and z3_library is None and spec_path is None,"L4/conditional parameters require their own recheck mode")
        elif mode=="l4":
            require(after is not None and l4_profile in l4.PROFILES and spec_path is None,"L4 recheck requires explicit second input and known profile")
        else:
            require(alleged.get("mode")==CONDITIONAL_MODES[mode]
                    and alleged.get("level")==("L3" if mode=="conditional-contract" else "L4"),"conditional receipt mode mismatch")
            require(spec_path is not None and z3_library is not None,"conditional recheck requires explicit spec and solver paths")
            require((after is not None)==(mode=="conditional-equiv"),"wrong conditional input count")
            require(l4_profile is None and object_path is None and machine_profile is None and budget==65536,
                    "legacy L4/L5/Shield parameters not supported for conditional replay")
        require(compiler is not None and isinstance(compiler_sha256,str) and typed.HEX.fullmatch(compiler_sha256),
                "explicit trusted compiler path and SHA-256 required")
        if mode in MODULE_MODES:
            manifest=sentinel.read_bounded(Path(manifest_path),module.MAX_MANIFEST,"explicit module manifest")
            solver=sentinel.read_bounded(Path(z3_library),module.pin.MAX_LIBRARY,"solver")
            require(digest(solver)==module.pin.Z3_SHA256,"Z3 pin mismatch; not loaded")
            with tempfile.TemporaryDirectory(prefix="dur-module-recheck-") as directory:
                lib=Path(directory)/"solver.so";lib.write_bytes(solver);lib.chmod(0o400)
                if mode=="module-contract":
                    observed=module.inspect(before,manifest,compiler=compiler,compiler_sha256=compiler_sha256,z3_library=lib,timeout=timeout)
                else:
                    observed=module_equiv.inspect(before,after,manifest,compiler=compiler,compiler_sha256=compiler_sha256,z3_library=lib,timeout=timeout)
        elif mode=="typed":
            observed=typed.inspect_report(before,compiler=compiler,compiler_sha256=compiler_sha256,function=function,budget=budget,
                                           object_path=object_path,machine_profile=machine_profile)
        elif mode=="l4":
            observed=l4.inspect_report(before,after,compiler=compiler,compiler_sha256=compiler_sha256,function=function,budget=budget,
                                       object_path=object_path,machine_profile=machine_profile,l4_profile=l4_profile,z3_library=z3_library,timeout=timeout)
        else:
            # Explicit source paths and original spec bytes are authority;
            # never recover mode, paths, pins or spec contents from receipt.
            spec=sentinel.read_bounded(Path(spec_path),conditional.MAX_SPEC,"conditional spec")
            solver=sentinel.read_bounded(Path(z3_library),conditional.pin.MAX_LIBRARY,"solver")
            require(digest(solver)==conditional.pin.Z3_SHA256,"Z3 pin mismatch; not loaded")
            with tempfile.TemporaryDirectory(prefix="dur-conditional-recheck-") as directory:
                lib=Path(directory)/"solver.so";lib.write_bytes(solver);lib.chmod(0o400)
                observed=conditional.inspect(CONDITIONAL_MODES[mode],before,after,spec,compiler=compiler,
                    compiler_sha256=compiler_sha256,function=function,z3_library=lib,timeout=timeout)
        require(observed.get("profile")==expected and observed.get("certified") is False
                and observed.get("certificate") is None,"recomputed report violates scope")
        actual=canonical(observed);require(len(actual)<=MAX_RECEIPT,"recomputed receipt exceeds size bound")
        report.update(recomputed_canonical_sha256=digest(actual),recomputed=observed,
                      requested_statuses=summarize_requested(observed,mode,machine_profile))
        # Unavailable trust is not proof of receipt tampering.
        if mode in MODULE_MODES:
            admitted=(observed.get("input",{}).get("admission")=="VERIFIED" if mode=="module-contract" else
                      observed.get("before",{}).get("admission")=="VERIFIED" and observed.get("after",{}).get("admission")=="VERIFIED")
            if observed.get("compiler_sha256")!=compiler_sha256 or not admitted:
                report["reason"]="Compiler authority or admission inconclusive; receipt cannot be replayed"
                return report
            requested,complete=module_coverage(observed,compiler_sha256,mode)
            if actual==normalized:
                report.update(status="MATCHED" if complete else "MATCHED_INCONCLUSIVE",
                              reason="Exact replay of module outcomes only" if complete else "Exact replay of incomplete/inconclusive module checks")
            elif complete:
                report.update(status="MISMATCH",reason="Recomputed module receipt differs; no proof or tamper attribution")
            else:
                report["reason"]="Module coverage incomplete or inconclusive; exact replay unavailable"
            return report
        if mode in CONDITIONAL_MODES:
            admitted=observed.get("before",{}).get("admission")=="VERIFIED"
            if mode=="conditional-equiv":admitted=admitted and observed.get("after",{}).get("admission")=="VERIFIED"
            if observed.get("compiler_sha256")!=compiler_sha256 or not admitted:
                report["reason"]="Compiler authority or admission inconclusive; receipt cannot be replayed"
                return report
            if observed["status"] in ("VERIFIED","FAILED"):
                require(observed.get("precondition_status")=="sat" and observed.get("z3_sha256")==conditional.pin.Z3_SHA256
                        and observed.get("z3_version")==conditional.pin.Z3_VERSION,"conditional solver authority inconclusive")
                if observed["status"]=="FAILED":
                    require(observed.get("vm_sha256")==compiler_sha256,"conditional counterexample VM authority inconclusive")
        elif observed.get("compiler_sha256")!=compiler_sha256 or observed["levels"]["L1"]["status"]=="UNKNOWN":
            report["reason"]="Compiler authority or admission inconclusive; receipt cannot be replayed"
            return report
        if actual!=normalized:
            if "UNKNOWN" in report["requested_statuses"].values():
                report["reason"]="At least one requested check is inconclusive; exact replay unavailable"
            else:
                report.update(status="MISMATCH",reason="Recomputed receipt differs; no proof or tamper attribution")
        elif any(v in ("UNKNOWN","UNSUPPORTED") for v in report["requested_statuses"].values()):
            report.update(status="MATCHED_INCONCLUSIVE",reason="Exact replay of inconclusive requested checks")
        else:
            report.update(status="MATCHED",reason="Exact replay of reported outcomes only")
    except (sentinel.Unknown,OSError,UnicodeError,TypeError,ValueError,RecursionError,KeyError,AttributeError) as err:
        report["reason"]=str(err)[:256]
    return report

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("receipt",type=Path);p.add_argument("before",type=Path)
    p.add_argument("--mode",choices=("typed","l4","conditional-contract","conditional-equiv","module-contract","module-equiv"),required=True);p.add_argument("--compiler",type=Path);p.add_argument("--compiler-sha256")
    p.add_argument("--function",default="main");p.add_argument("--budget",type=int,default=65536);p.add_argument("--after",type=Path)
    p.add_argument("--l4-profile");p.add_argument("--z3-library",type=Path);p.add_argument("--timeout-ms",type=int,default=2000)
    p.add_argument("--spec",type=Path);p.add_argument("--manifest",type=Path);p.add_argument("--object",type=Path);p.add_argument("--machine-profile")
    a=p.parse_args()
    r=recheck(a.receipt,a.before,mode=a.mode,compiler=a.compiler,compiler_sha256=a.compiler_sha256,function=a.function,budget=a.budget,
              after=a.after,z3_library=a.z3_library,l4_profile=a.l4_profile,timeout=a.timeout_ms,object_path=a.object,machine_profile=a.machine_profile,spec_path=a.spec,manifest_path=a.manifest)
    print(json.dumps(r,sort_keys=True))
    return {"MATCHED":0,"MISMATCH":3}.get(r["status"],2)

if __name__=="__main__":sys.exit(main())
