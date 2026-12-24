#!/usr/bin/env python3
"""Independent narrow IR8 i64 leaf -> LLVM19 ARM64 Mach-O object proof."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import struct
import subprocess
import sys

import sentinel
import verify_source

PROFILE = "dur3-l5-ir8-i64-leaf-macho-arm64-v1"
SCOPE = ("Selected IR8 all-i64 leaf symbol, complete exact ARM64 machine interval. "
         "AAPCS64 call, valid writable aligned 8-byte output pointer, signed i64 inputs; "
         "only result/status/no-store-on-trap. Not linked code, source correctness, "
         "other functions, fuel/trace, Bool ABI or whole-program certification.")
require = sentinel.require
Unknown = sentinel.Unknown
MAX_FUNCS = 64
SPAN = re.compile(r"0|[1-9][0-9]{0,4}")
CONST = re.compile(r"const (0|[1-9][0-9]{0,4})")
RET = 0xd65f03c0
ZERO = 0x2a1f03e0


def digest(data):
    return hashlib.sha256(data).hexdigest()


def pattern_for(rows, count):
    """Strict syntactic whitelist, exact full-function instruction templates."""
    if count == 0 and len(rows) == 2 and rows[-1] == "ret":
        c = CONST.fullmatch(rows[0])
        if c and int(c[1]) <= 65535:
            value = int(c[1])
            # Nullary ABI: X0=out. Preserve it in X8 before setting W0.
            # A zero store uses XZR. Positive u16 immediate uses MOVZ W9.
            return ("constant", (0xaa0003e8, ZERO, 0xf900011f, RET) if value == 0
                    else (0xaa0003e8, 0x52800009 | (value << 5), ZERO, 0xf9000109, RET))
    if count == 1:
        if rows == ["arg 0", "ret"]:
            return "copy-arg0", (0xaa0003e8, ZERO, 0xf9000028, RET)
        if rows == ["arg 0", "bitnot", "ret"]:
            return "total-bitnot", (0xaa2003e8, ZERO, 0xf9000028, RET)
        if rows == ["arg 0", "neg", "ret"]:
            return "checked-neg", (0xeb0003e8, 0x54000067, 0x52800020, RET,
                                   ZERO, 0xf9000028, RET)
    if count == 2:
        if rows == ["arg 1", "ret"]:
            return "copy-arg1", (ZERO, 0xf9000041, RET)
        if len(rows) == 4 and rows[:2] == ["arg 0", "arg 1"] and rows[3] == "ret":
            op = rows[2]
            logic = {"bitand": 0x8a010008, "bitor": 0xaa010008, "bitxor": 0xca010008}
            if op in logic:
                return "total-" + op, (logic[op], ZERO, 0xf9000048, RET)
            if op in ("add", "sub"):
                # ADDS/SUBS X8,X0,X1, branch on V clear exactly +12 to
                # success; failure sets W0=1 and returns without store.
                first = 0xab010008 if op == "add" else 0xeb010008
                return "checked-" + op, (first, 0x54000067, 0x52800020, RET,
                                        ZERO, 0xf9000048, RET)
    raise Unknown("IR8 operation/signature outside narrow machine leaf profile")


def parse_module(ir, selected):
    require(isinstance(ir, bytes) and 0 < len(ir) <= sentinel.MAX_IR and ir.endswith(b"\n"),
            "invalid IR length or final LF")
    require(sentinel.ir5_name_ok(selected, True), "invalid selected name")
    lines = ir[:-1].decode("ascii").split("\n")
    require(lines[0] == "DURIR 8 i64-bool-checked", "requires exact IR8 header")
    entries = {}
    i, last = 1, ""
    while i < len(lines):
        fields = lines[i].split(" ")
        i += 1
        require(5 <= len(fields) <= 7 and fields[0] == "fn", "invalid typed leaf header")
        _, name, start, end, result, *params = fields
        require(name > last and sentinel.ir5_name_ok(name, True) and len(entries) < MAX_FUNCS,
                "invalid function names, ordering or inventory")
        last = name
        require(result == "i64" and SPAN.fullmatch(start) and SPAN.fullmatch(end)
                and 0 <= int(start) < int(end) <= sentinel.MAX_SOURCE,
                "requires typed i64 result and canonical span")
        names = []
        for p in params:
            pair = p.split(":")
            require(len(pair) == 2 and pair[1] == "i64" and sentinel.ir5_name_ok(pair[0], False),
                    "requires exact i64 parameter")
            names.append(pair[0])
        require(len(names) == len(set(names)), "duplicate parameter")
        rows = []
        while i < len(lines) and lines[i] != "end":
            require(len(rows) < 4, "body outside bounded leaf profile")
            rows.append(lines[i])
            i += 1
        require(i < len(lines), "unterminated function")
        i += 1
        if name == "main":
            require(not params and rows == ["const 0", "ret"], "requires nullary zero main")
        kind, pattern = pattern_for(rows, len(params))
        entries[name] = (kind, pattern, [int(start), int(end)])
    require(selected in entries and "main" in entries, "missing selected function or main")
    return entries


def function_bytes(obj, names, name):
    """Strict LLVM19 thin Mach-O layout; prove only one text symbol interval.

    This profile intentionally refuses other object arrangements. The unwind
    section is bounded and outside the selected machine range; its contents
    and later interpretation by a linker are not certified.
    """
    require(isinstance(obj, bytes) and len(obj) <= sentinel.MAX_OBJECT, "object exceeds size limit")
    require(sentinel.unpack("8I", obj) == (0xfeedfacf, 0x0100000c, 0, 1, 4, 360, 0x2000, 0),
            "requires exact baseline ARM64 LLVM19 relocatable object shape")
    seg = sentinel.unpack("II16sQQQQIIII", obj, 32)
    require(seg[:4] == (0x19, 232, b"\0"*16, 0) and seg[5] == 392
            and seg[4] == seg[6] and seg[7:] == (7, 7, 2, 0), "invalid object segment")
    text = sentinel.unpack("16s16sQQIIIIIIII", obj, 104)
    unwind = sentinel.unpack("16s16sQQIIIIIIII", obj, 184)
    require(text[:3] == (b"__text".ljust(16, b"\0"), b"__TEXT".ljust(16, b"\0"), 0)
            and 0 < text[3] <= MAX_FUNCS*28 and text[3] % 4 == 0
            and text[4:] == (392, 2, 0, 0, 0x80000400, 0, 0, 0),
            "invalid pure text section or relocation")
    require(unwind[:2] == (b"__compact_unwind", b"__LD".ljust(16, b"\0"))
            and unwind[2] == (text[3] + 7) & ~7 and unwind[3] == 32*len(names)
            and unwind[4] == 392+unwind[2] and unwind[5] == 3
            and unwind[6] == unwind[4]+unwind[3] and unwind[7] == len(names)
            and unwind[8:] == (0x02000000, 0, 0, 0)
            and seg[4] == unwind[2]+unwind[3], "invalid separated unwind section")
    require(sentinel.unpack("6I", obj, 264) == (0x32, 24, 1, 0xb0000, 0, 0),
            "requires macOS ARM64 build version command")
    tag, size, symoff, nsyms, stroff, strlen = sentinel.unpack("6I", obj, 288)
    require((tag, size) == (2, 24) and nsyms == len(names)+2
            and symoff == unwind[6]+8*unwind[7] and stroff == symoff+16*nsyms
            and stroff+strlen == len(obj), "invalid, overlapping or trailing object tables")
    require(sentinel.unpack("20I", obj, 312) == (0xb, 80, 0, 2, 2, len(names), nsyms, 0) + (0,)*12,
            "unexpected dynamic symbol data")
    sentinel.part(obj, 392, text[3])
    sentinel.part(obj, unwind[4], unwind[3])
    sentinel.part(obj, unwind[6], 8*unwind[7])
    symbols = sentinel.part(obj, symoff, nsyms*16)
    strings = sentinel.part(obj, stroff, strlen)
    rows = [(sentinel.zname(strings, ix), typ, sec, desc, value)
            for ix, typ, sec, desc, value in struct.iter_unpack("<IBBHQ", symbols)]
    require(rows[:2] == [(b"ltmp0", 0xe, 1, 0, 0),
                        (b"ltmp1", 0xe, 2, 0, unwind[2])], "unexpected local symbols")
    expected = [b"_dur8_"+n.encode("ascii") for n in names]
    require([r[0] for r in rows[2:]] == expected, "symbol inventory or namespace mismatch")
    starts = {}
    for r in rows[2:]:
        sym, typ, sec, desc, value = r
        require((typ, sec, desc) == (0xf, 1, 0) and 0 <= value < text[3] and value%4 == 0
                and value not in starts.values(), "invalid external symbol or overlapping entry")
        starts[sym] = value
    require(min(starts.values()) == 0, "unaccounted text prefix")
    start = starts[b"_dur8_"+name.encode("ascii")]
    end = min([text[3], *[v for v in starts.values() if v > start]])
    return sentinel.part(obj, 392+start, end-start), 392+start


def verify(code, pattern):
    require(len(code) == 4*len(pattern), "symbol size differs from complete template")
    for i, word in enumerate(pattern):
        actual, = sentinel.unpack("I", code, i*4)
        require(actual == word, f"machine word differs: expected 0x{word:08x}, got 0x{actual:08x}", i*4)
    return len(code)


def base(name):
    return {"profile": PROFILE, "scope": SCOPE, "symbol": "_dur8_"+name, "status": "UNVERIFIED"}


def check(ir, obj, name, source=None):
    r = base(name)
    offset = None
    try:
        require(len(ir) <= sentinel.MAX_IR and len(obj) <= sentinel.MAX_OBJECT
                and (source is None or len(source) <= sentinel.MAX_SOURCE), "input exceeds profile bound")
        r.update(ir_sha256=digest(ir), object_sha256=digest(obj))
        entries = parse_module(ir, name)
        kind, pattern, span = entries[name]
        if source is not None:
            require(span[1] <= len(source), "selected source span exceeds snapshot")
            r["source_sha256"] = digest(source)
        code, offset = function_bytes(obj, list(entries), name)
        checked = verify(code, pattern)
        r.update(status="VERIFIED_LEAF", proof_kind=kind, source_span=span,
                 object_offset=offset, checked_bytes=checked)
    except (Unknown, UnicodeError) as e:
        r["reason"] = str(e)
        if offset is not None and getattr(e, "offset", None) is not None:
            r["instruction_offset"] = e.offset
            r["object_offset"] = offset+e.offset
    return r


def check_files(ir_path, object_path, name, *, source_path=None, dur=None):
    r = base(name)
    try:
        require((source_path is None) == (dur is None), "source replay requires both --source and --dur")
        ir = sentinel.read_bounded(ir_path, sentinel.MAX_IR, "IR")
        obj = sentinel.read_bounded(object_path, sentinel.MAX_OBJECT, "object")
        if source_path is None:
            return check(ir, obj, name)
        r.update(provenance_profile="dur3-typed-source-replay-v1", source_ir_match=False,
                 provenance_scope="exact canonical typed lowering by supplied trusted compiler snapshot; not independent frontend proof")
        source = sentinel.read_bounded(source_path, sentinel.MAX_SOURCE, "source")
        require(os.access(dur, os.X_OK), "trusted compiler path is not executable")
        compiler = sentinel.read_bounded(dur, verify_source.COMPILER_LIMIT, "compiler")
        r.update(source_sha256=digest(source), ir_sha256=digest(ir), object_sha256=digest(obj),
                 compiler_sha256=digest(compiler))
        reproduced = verify_source.lower_snapshot(compiler, source, typed=True)
        r["reproduced_ir_sha256"] = digest(reproduced)
        if reproduced != ir:
            r.update(status="SOURCE_IR_MISMATCH", reason="compiler-emitted typed IR differs from supplied IR")
            return r
        r["source_ir_match"] = True
        r.update(check(ir, obj, name, source))
    except (OSError, Unknown, subprocess.SubprocessError) as e:
        r["reason"] = str(e)
    return r


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ir", type=Path)
    parser.add_argument("object", type=Path)
    parser.add_argument("function")
    parser.add_argument("--source", type=Path)
    parser.add_argument("--dur", type=Path, help="explicitly trusted local compiler snapshot")
    args = parser.parse_args()
    result = check_files(args.ir, args.object, args.function, source_path=args.source, dur=args.dur)
    print(json.dumps(result, sort_keys=True))
    sys.exit(0 if result["status"] == "VERIFIED_LEAF" else 3 if result["status"] == "SOURCE_IR_MISMATCH" else 2)
