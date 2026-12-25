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

PROFILE="dur3-sentinel-receipt-recheck-v1"
SCOPE=("Recompute exact scoped Sentinel report with independently provided trusted compiler pin, "
       "inputs, solver and requested profiles; compare all receipt fields. Not proof certificate, "
       "signature verification, new program proof or authenticity of receipt origin.")
MAX_RECEIPT=262144
require=sentinel.require
CONDITIONAL_MODES={"conditional-contract":"contract","conditional-equiv":"equiv"}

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
    require(doc.get("profile") in (typed.PROFILE,l4.PROFILE,conditional.REPORT),"unknown receipt profile")
    require(doc.get("certified") is False and "certificate" in doc and doc["certificate"] is None,
            "receipt falsely claims certification or lacks explicit scope")
    # Canonicalization rejects nonfinite floats (including parsing 1e999).
    canonical(doc)
    return doc

def canonical(doc):
    return json.dumps(doc,sort_keys=True,ensure_ascii=True,allow_nan=False,separators=(",",":")).encode("ascii")

def summarize_requested(report,mode,machine_profile):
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
            after=None,z3_library=None,l4_profile=None,timeout=2000,object_path=None,machine_profile=None,spec_path=None):
    report={"profile":PROFILE,"scope":SCOPE,"status":"UNKNOWN","certified":False,"certificate":None}
    try:
        # Receipt is always data; paths, pins, profile names and execution
        # options are supplied separately and never sourced from its fields.
        raw=sentinel.read_bounded(Path(receipt_path),MAX_RECEIPT,"receipt")
        report["receipt_bytes_sha256"]=digest(raw)
        alleged=parse_receipt(raw);normalized=canonical(alleged)
        report["receipt_canonical_sha256"]=digest(normalized)
        require(len(normalized)<=MAX_RECEIPT,"canonical receipt exceeds size bound")
        require(mode in ("typed","l4") or mode in CONDITIONAL_MODES,"explicit recheck mode required")
        expected=typed.PROFILE if mode=="typed" else l4.PROFILE if mode=="l4" else conditional.REPORT
        require(alleged["profile"]==expected,"receipt mode mismatch")
        if mode=="typed":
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
        if mode=="typed":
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
    except (sentinel.Unknown,OSError,UnicodeError,TypeError,ValueError,RecursionError,KeyError) as err:
        report["reason"]=str(err)[:256]
    return report

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("receipt",type=Path);p.add_argument("before",type=Path)
    p.add_argument("--mode",choices=("typed","l4","conditional-contract","conditional-equiv"),required=True);p.add_argument("--compiler",type=Path);p.add_argument("--compiler-sha256")
    p.add_argument("--function",default="main");p.add_argument("--budget",type=int,default=65536);p.add_argument("--after",type=Path)
    p.add_argument("--l4-profile");p.add_argument("--z3-library",type=Path);p.add_argument("--timeout-ms",type=int,default=2000)
    p.add_argument("--spec",type=Path);p.add_argument("--object",type=Path);p.add_argument("--machine-profile")
    a=p.parse_args()
    r=recheck(a.receipt,a.before,mode=a.mode,compiler=a.compiler,compiler_sha256=a.compiler_sha256,function=a.function,budget=a.budget,
              after=a.after,z3_library=a.z3_library,l4_profile=a.l4_profile,timeout=a.timeout_ms,object_path=a.object,machine_profile=a.machine_profile,spec_path=a.spec)
    print(json.dumps(r,sort_keys=True))
    return {"MATCHED":0,"MISMATCH":3}.get(r["status"],2)

if __name__=="__main__":sys.exit(main())
