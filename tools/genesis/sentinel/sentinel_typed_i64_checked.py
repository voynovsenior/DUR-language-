#!/usr/bin/env python3
"""Independent exact typed IR8 checked direct arithmetic machine leaves."""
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
import sentinel_typed_i64 as arm
import sentinel_typed_i64_elf as elf
import verify_source

ARM_PROFILE = "dur3-l5-ir8-i64-checked-direct-macho-arm64-v1"
ELF_PROFILE = "dur3-l5-ir8-i64-checked-direct-elf-x86_64-v1"
MAX_FUNCS = 16
IDENT = b"\x7fELF\x02\x01\x01" + b"\0"*9
SPAN = re.compile(r"0|[1-9][0-9]{0,4}")
require = sentinel.require
Unknown = sentinel.Unknown

# ARM64: exact LLVM19 patterns. Every word, branch displacement, store and
# return is matched. Derived independently from instruction semantics.
ARM_MAIN = (0xaa0003e8, 0x2a1f03e0, 0xf900011f, 0xd65f03c0)
ARM_DIV_GUARD = (0xd2f00009, 0xaa0003e8, 0xeb09001f, 0x52800020, 0xba410820, 0x1a9f17e9)
ARM_PATTERNS = {
    "mul": (0x9b017c08, 0x9b417c09, 0xeb88fd3f, 0x54000060,
            0x52800020, 0xd65f03c0, 0x2a1f03e0, 0xf9000048, 0xd65f03c0),
    "div": ARM_DIV_GUARD + (0xb40000a1, 0x35000089, 0x9ac10d08, 0x2a1f03e0, 0xf9000048, 0xd65f03c0),
    "rem": ARM_DIV_GUARD + (0xb40000c1, 0x350000a9, 0x9ac10d09, 0x2a1f03e0, 0x9b01a128, 0xf9000048, 0xd65f03c0),
    "shl": (0xf100fc3f, 0x540000a8, 0x9ac12008, 0x9ac12909, 0xeb00013f, 0x54000060,
            0x52800020, 0xd65f03c0, 0x2a1f03e0, 0xf9000048, 0xd65f03c0),
    "shr": (0xf101003f, 0x54000063, 0x52800020, 0xd65f03c0, 0xaa0003e8,
            0x2a1f03e0, 0x9ac12908, 0xf9000048, 0xd65f03c0),
}
# x86-64 System V: RDX is output pointer until preserved into RCX for IDIV.
# OR of (a xor MIN) and (~b) is zero exactly on MIN/-1. SETE AL records it;
# zero divisor/overflow branch to EAX=1; RET before CQO/IDIV.
X86_DIV_GUARD = bytes.fromhex(
    "48 89 d1 48 b8 00 00 00 00 00 00 00 80 48 31 f8 48 89 f2 48 f7 d2 "
    "48 09 c2 0f 94 c0 48 85 f6 74 12 84 c0 75 0e 48 89 f8 48 99 48 f7 fe"
)
X86_FAIL = bytes.fromhex("b8 01 00 00 00 c3")
X86_ZERO_RET = bytes.fromhex("31 c0 c3")
X86_MAIN = bytes.fromhex("48 c7 07 00 00 00 00 31 c0 c3")
X86_PATTERNS = {
    "mul": bytes.fromhex("48 0f af fe 71 06") + X86_FAIL + bytes.fromhex("48 89 3a") + X86_ZERO_RET,
    "div": X86_DIV_GUARD + bytes.fromhex("48 89 01") + X86_ZERO_RET + X86_FAIL,
    "rem": X86_DIV_GUARD + bytes.fromhex("48 89 11") + X86_ZERO_RET + X86_FAIL,
    "shl": bytes.fromhex("48 83 fe 3f 77 14 48 89 f1 48 89 f8 48 d3 e0 48 89 c6 48 d3 fe 48 39 fe 74 06")
           + X86_FAIL + bytes.fromhex("48 89 02") + X86_ZERO_RET,
    "shr": bytes.fromhex("48 83 fe 3f 76 06") + X86_FAIL + bytes.fromhex("89 f1 48 d3 ff 48 89 3a") + X86_ZERO_RET,
}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def arm_bytes(words):
    return struct.pack("<" + "I"*len(words), *words)


def profile_for(target):
    if target == "arm64-macos":
        return ARM_PROFILE
    if target == "x86_64-linux":
        return ELF_PROFILE
    raise Unknown("unsupported checked-direct machine target")


def scope_for(target):
    abi = ("AAPCS64, valid X30 return address" if target == "arm64-macos" else
           "System V AMD64, valid ordinary return stack" if target == "x86_64-linux" else "unknown ABI")
    return ("Selected IR8 direct checked i64 mul/div/rem/shl/shr complete machine symbol; "
            + abi + ", valid ordinary writable aligned 8-byte output pointer, signed i64 inputs; "
            "result/status/no-store-on-trap only. Not source lowering correctness, linked code, "
            "other symbols, alignment padding, Bool ABI, fuel/trace or whole-program certification.")


def parse_module(ir, selected, target):
    """Independent narrow IR8 subset; previous leaf profiles stay unchanged."""
    profile_for(target)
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
        require(len(fields) in (5,7) and fields[0] == "fn", "invalid typed checked-direct header")
        _, name, start, end, result, *params = fields
        require(name > last and sentinel.ir5_name_ok(name, True) and len(entries) < MAX_FUNCS,
                "invalid function names, ordering or inventory")
        last = name
        require(result == "i64" and SPAN.fullmatch(start) and SPAN.fullmatch(end)
                and 0 <= int(start) < int(end) <= sentinel.MAX_SOURCE, "requires typed i64 result and canonical span")
        names = []
        for p in params:
            pair = p.split(":")
            require(len(pair) == 2 and pair[1] == "i64" and sentinel.ir5_name_ok(pair[0], False), "requires exact i64 parameter")
            names.append(pair[0])
        require(len(names) == len(set(names)), "duplicate parameter")
        rows = []
        while i < len(lines) and lines[i] != "end":
            require(len(rows) < 4, "body outside bounded direct checked profile")
            rows.append(lines[i]); i += 1
        require(i < len(lines), "unterminated function")
        i += 1
        if name == "main":
            require(not params and rows == ["const 0", "ret"], "requires nullary zero main")
            kind = "constant-zero-main"
            code = arm_bytes(ARM_MAIN) if target == "arm64-macos" else X86_MAIN
        else:
            require(len(params) == 2 and len(rows) == 4 and rows[:2] == ["arg 0", "arg 1"]
                    and rows[2] in ARM_PATTERNS and rows[3] == "ret", "requires direct checked mul/div/rem/shl/shr")
            operation = rows[2]
            kind = "checked-"+operation
            code = arm_bytes(ARM_PATTERNS[operation]) if target == "arm64-macos" else X86_PATTERNS[operation]
        entries[name] = (kind, code, [int(start), int(end)])
    require(selected in entries and "main" in entries and len(entries) >= 2, "missing checked selected function or main")
    return entries


# The longer checked templates use separate ELF layout admission. LLVM's
# .eh_frame size is 24+20*N rounded to eight; the earlier odd-count fixture
# naturally used 28+20*N. Keep that old narrow profile untouched.
def align(value, n):
    return (value+n-1) & ~(n-1)


def elf_function_bytes(obj, entries, name):
    """Strict narrow LLVM19 ELF64 shape; all relocations target unwind, not text."""
    require(isinstance(obj, bytes) and len(obj) <= sentinel.MAX_OBJECT, "object exceeds size limit")
    head = sentinel.unpack("16sHHIQQQIHHHHHH", obj)
    require(head[:6] == (IDENT, 1, 62, 1, 0, 0) and head[7:] == (0, 64, 0, 0, 64, 7, 1),
            "requires exact ELF64 little-endian System V x86-64 relocatable shape")
    shoff = head[6]
    require(shoff >= 64 and shoff%8 == 0 and shoff+7*64 == len(obj), "invalid or trailing section table range")
    sections = [sentinel.unpack("IIQQQQIIQQ", obj, shoff+64*i) for i in range(7)]
    require(sections[0] == (0,)*10, "unexpected null section")
    strings, text, stack, unwind, rela, symbols = sections[1:]
    count = len(entries)
    # Header indices and flags are constrained independently of names. The
    # exact seven sections reject arbitrary text relocation targets.
    require(strings[1:4] == (3, 0, 0) and strings[6:] == (0, 0, 1, 0), "invalid shared string table")
    require(text[1:5] == (1, 6, 0, 64) and 0 < text[5] <= MAX_FUNCS*64
            and text[6:] == (0, 0, 16, 0), "invalid allocated executable nonwritable text")
    text_end = 64+text[5]
    require(stack[1:] == (1, 0, 0, text_end, 0, 0, 0, 1, 0), "invalid nonexecutable empty GNU stack section")
    require(unwind[1:] == (0x70000001, 2, 0, align(text_end,8), align(24+20*count,8), 0, 0, 8, 0), "invalid separated unwind section")
    require(symbols[1:] == (2, 0, 0, align(unwind[4]+unwind[5],8), 24*(count+3), 1, 3, 8, 24), "invalid symbol table metadata")
    require(rela[1:] == (4, 0x40, 0, symbols[4]+symbols[5], 24*count, 6, 4, 8, 24), "requires relocations only in unwind section")
    require(strings[4] == rela[4]+rela[5] and 0 < strings[5] <= sentinel.MAX_SYMBOL_NAME*(count+8)
            and align(strings[4]+strings[5],8) == shoff, "invalid or overlapping string table")
    # Validate all declared ranges and the only structural alignment gaps.
    strtab = sentinel.part(obj, strings[4], strings[5])
    require(len(strtab) >= 3 and strtab[:1] == b"\0" and strtab[-1:] == b"\0"
            and strtab[-2] != 0, "invalid or padded string table terminators")
    require([sentinel.zname(strtab, s[0]) for s in sections] == [b"", b".strtab", b".text", b".note.GNU-stack", b".eh_frame", b".rela.eh_frame", b".symtab"], "section names mismatch")
    sentinel.part(obj, text[4], text[5])
    sentinel.part(obj, unwind[4], unwind[5])
    table = sentinel.part(obj, symbols[4], symbols[5])
    relocs = sentinel.part(obj, rela[4], rela[5])
    for first, last in [(text_end, unwind[4]), (unwind[4]+unwind[5],symbols[4]), (strings[4]+strings[5],shoff)]:
        require(not any(sentinel.part(obj, first, last-first)), "nonzero structural alignment padding")
    rows = [(sentinel.zname(strtab, ix), info, other, sec, value, size)
            for ix, info, other, sec, value, size in struct.iter_unpack("<IBBHQQ", table)]
    require(rows[:3] == [(b"",0,0,0,0,0), (b"genesis_typed",4,0,0xfff1,0,0), (b"",3,0,2,0,0)],
            "unexpected local/undefined symbols")
    require([r[0] for r in rows[3:]] == [b"dur8_"+n.encode("ascii") for n in entries],
            "global function namespace or inventory mismatch")
    # ELF supplies st_size, unlike Mach-O. Validate every entry's exact
    # promised size and nonoverlapping aligned address. Padding between
    # entries is outside every proof, not treated as an instruction suffix.
    ranges = {}
    prev_end = 0
    for n, r in zip(entries, rows[3:]):
        _, info, other, sec, value, size = r
        require((info,other,sec) == (0x12,0,2) and value == align(prev_end,16)
                and size == len(entries[n][1]) and 0 < size and value+size <= text[5],
                "invalid function linkage, size, alias or overlap")
        ranges[n] = (value, size)
        prev_end = value+size
    require(prev_end == text[5], "unaccounted text suffix")
    # Unwind relocations refer to section symbol #2 and the exact text
    # entries, but writes target only .eh_frame (sh_info==4), not .text.
    # This is metadata shape validation, not unwind semantics or link proof.
    for i, (off, info, addend) in enumerate(struct.iter_unpack("<QQq", relocs)):
        require(off == 32+20*i and off+4 <= unwind[5] and info == (2<<32)|2
                and addend == ranges[list(entries)[i]][0], "unexpected unwind relocation")
    start, size = ranges[name]
    offset = text[4]+start
    return sentinel.part(obj, offset, size), offset



def base(name, target):
    return {"profile": ARM_PROFILE if target == "arm64-macos" else ELF_PROFILE if target == "x86_64-linux" else "unsupported",
            "target": target, "scope": scope_for(target), "symbol": ("_dur8_" if target == "arm64-macos" else "dur8_")+name,
            "status": "UNVERIFIED"}


def check(ir, obj, name, target, source=None):
    r = base(name, target)
    offset = None
    try:
        require(len(ir) <= sentinel.MAX_IR and len(obj) <= sentinel.MAX_OBJECT
                and (source is None or len(source) <= sentinel.MAX_SOURCE), "input exceeds profile bound")
        r.update(ir_sha256=digest(ir), object_sha256=digest(obj))
        entries = parse_module(ir, name, target)
        kind, expected, span = entries[name]
        if source is not None:
            require(span[1] <= len(source), "selected source span exceeds snapshot")
            r["source_sha256"] = digest(source)
        if target == "arm64-macos":
            code, offset = arm.function_bytes(obj, list(entries), name)
        else:
            code, offset = elf_function_bytes(obj, entries, name)
        # Same exact byte comparison utility; no legacy profile fallback.
        checked = elf.verify(code, expected)
        r.update(status="VERIFIED_LEAF", proof_kind=kind, source_span=span,
                 object_offset=offset, checked_bytes=checked)
    except (Unknown, UnicodeError) as e:
        r["reason"] = str(e)
        if offset is not None and getattr(e, "offset", None) is not None:
            r["instruction_offset"] = e.offset
            r["object_offset"] = offset+e.offset
    return r


def check_files(ir_path, object_path, name, target, *, source_path=None, dur=None):
    r = base(name, target)
    try:
        profile_for(target)
        require((source_path is None) == (dur is None), "source replay requires both --source and --dur")
        ir = sentinel.read_bounded(ir_path, sentinel.MAX_IR, "IR")
        obj = sentinel.read_bounded(object_path, sentinel.MAX_OBJECT, "object")
        if source_path is None:
            return check(ir, obj, name, target)
        r.update(provenance_profile="dur3-typed-source-replay-v1", source_ir_match=False,
                 provenance_scope="exact canonical typed lowering by supplied trusted compiler snapshot; not independent frontend proof")
        source = sentinel.read_bounded(source_path, sentinel.MAX_SOURCE, "source")
        require(os.access(dur, os.X_OK), "trusted compiler path is not executable")
        compiler = sentinel.read_bounded(dur, verify_source.COMPILER_LIMIT, "compiler")
        r.update(source_sha256=digest(source), ir_sha256=digest(ir), object_sha256=digest(obj), compiler_sha256=digest(compiler))
        reproduced = verify_source.lower_snapshot(compiler, source, typed=True)
        r["reproduced_ir_sha256"] = digest(reproduced)
        if reproduced != ir:
            r.update(status="SOURCE_IR_MISMATCH", reason="compiler-emitted typed IR differs from supplied IR")
            return r
        r["source_ir_match"] = True
        r.update(check(ir, obj, name, target, source))
    except (OSError, Unknown, subprocess.SubprocessError) as e:
        r["reason"] = str(e)
    return r


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ir", type=Path)
    parser.add_argument("object", type=Path)
    parser.add_argument("function")
    parser.add_argument("--target", required=True, choices=("arm64-macos", "x86_64-linux"))
    parser.add_argument("--source", type=Path)
    parser.add_argument("--dur", type=Path, help="explicitly trusted local compiler snapshot")
    args = parser.parse_args()
    result = check_files(args.ir, args.object, args.function, args.target, source_path=args.source, dur=args.dur)
    print(json.dumps(result, sort_keys=True))
    sys.exit(0 if result["status"] == "VERIFIED_LEAF" else 3 if result["status"] == "SOURCE_IR_MISMATCH" else 2)
