#!/usr/bin/env python3
"""Independent narrow IR8 i64 leaf -> LLVM19 x86-64 ELF object proof."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import struct
import subprocess
import sys

import sentinel
import sentinel_typed_i64 as typed_ir
import verify_source

PROFILE = "dur3-l5-ir8-i64-leaf-elf-x86_64-v1"
SCOPE = ("Selected IR8 all-i64 leaf symbol, complete exact x86-64 System V ELF "
         "function interval. System V AMD64 call, valid writable aligned 8-byte "
         "output pointer and valid return stack; signed i64 inputs; only result/status/"
         "no-store-on-trap. Not linked code, source correctness, other functions, "
         "alignment padding, fuel/trace, Bool ABI, Windows ABI or whole-program proof.")
require = sentinel.require
Unknown = sentinel.Unknown
IDENT = b"\x7fELF\x02\x01\x01" + b"\0"*9
RET = bytes.fromhex("c3")
ZERO = bytes.fromhex("31 c0")
FAIL = bytes.fromhex("b8 01 00 00 00 c3")
STORE2 = bytes.fromhex("48 89 3a")
STORE1 = bytes.fromhex("48 89 3e")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def parse_module(ir, selected):
    """Share only the already independent narrow IR syntax admission.

    Machine expectations below are x86-64 byte templates, not ARM64
    instruction translations. Constants are read directly from admitted IR.
    """
    admitted = typed_ir.parse_module(ir, selected)
    lines = ir[:-1].decode("ascii").split("\n")
    constants = {}
    for i, line in enumerate(lines):
        if line.startswith("fn ") and lines[i+1].startswith("const "):
            constants[line.split(" ")[1]] = int(lines[i+1][6:])
    entries = {}
    for name, (kind, _arm_pattern, span) in admitted.items():
        if kind == "constant":
            value = constants[name]
            # movq imm32,(%rdi) sign-extends imm32; admitted u16 values
            # are representable with exact positive/zero i64 bits.
            code = bytes.fromhex("48 c7 07") + struct.pack("<I", value) + ZERO + RET
        elif kind == "copy-arg0":
            code = STORE1 + ZERO + RET
        elif kind == "copy-arg1":
            code = bytes.fromhex("48 89 32") + ZERO + RET
        elif kind == "total-bitnot":
            code = bytes.fromhex("48 f7 d7") + STORE1 + ZERO + RET
        elif kind in ("total-bitand", "total-bitor", "total-bitxor"):
            first = {"total-bitand": "48 21 f7", "total-bitor": "48 09 f7", "total-bitxor": "48 31 f7"}[kind]
            code = bytes.fromhex(first) + STORE2 + ZERO + RET
        elif kind in ("checked-add", "checked-sub", "checked-neg"):
            first = {"checked-add": "48 01 f7", "checked-sub": "48 29 f7", "checked-neg": "48 f7 df"}[kind]
            # JNO rel8=6 at offset 3 lands exactly at offset 11, skipping
            # MOV EAX,1; RET. OF=1 failure never reaches the output store.
            code = bytes.fromhex(first + " 71 06") + FAIL + (STORE1 if kind == "checked-neg" else STORE2) + ZERO + RET
        else:
            raise Unknown("operation outside x86-64 typed leaf profile")
        entries[name] = (kind, code, span)
    return entries


def align(value, n):
    return (value+n-1) & ~(n-1)


def validate_canonical_unwind(obj, unwind, relocs, ranges):
    """Admit only LLVM19's stackless zR CIE and one exact FDE per text symbol.

    Metadata validation does not certify unwinding or post-link behavior.
    The final FDE includes 4 zero DW_CFA_nop bytes only for odd counts.
    All initial-location fields must be zero before their unique PC32 relocations.
    """
    count = len(ranges)
    require(count > 0 and unwind[5] == align(24+20*count,8),
            "invalid canonical unwind extent")
    expected = bytearray.fromhex("1400000000000000017a5200017810011b0c070890010000")
    for i, (start, size) in enumerate(ranges.values()):
        pad = 4 if i == count-1 and count%2 else 0
        # FDE length excludes itself; CIE back-pointer is measured from
        # the pointer field at FDE start + 4 to CIE offset zero.
        expected.extend(struct.pack("<IIIII",16+pad,28+20*i,0,size,0))
        expected.extend(b"\0"*pad)
    require(sentinel.part(obj, unwind[4], unwind[5]) == expected,
            "noncanonical CIE/FDE metadata or text range")
    require(len(relocs) == 24*count, "invalid canonical unwind relocation extent")
    for i, ((off, info, addend), (start, _size)) in enumerate(
            zip(struct.iter_unpack("<QQq",relocs), ranges.values())):
        require(off == 32+20*i and off+4 <= unwind[5] and
                info == (2<<32)|2 and addend == start, "unexpected unwind relocation")


def function_bytes(obj, entries, name):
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
    require(text[1:5] == (1, 6, 0, 64) and 0 < text[5] <= typed_ir.MAX_FUNCS*32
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
    validate_canonical_unwind(obj, unwind, relocs, ranges)
    start, size = ranges[name]
    offset = text[4]+start
    return sentinel.part(obj, offset, size), offset


def verify(code, expected):
    require(len(code) == len(expected), "function size differs from complete x86 template")
    for i, (actual, want) in enumerate(zip(code, expected)):
        require(actual == want, f"machine byte differs: expected 0x{want:02x}, got 0x{actual:02x}", i)
    return len(code)


def base(name):
    return {"profile": PROFILE, "scope": SCOPE, "symbol": "dur8_"+name, "status": "UNVERIFIED"}


def check(ir, obj, name, source=None):
    r = base(name)
    offset = None
    try:
        require(len(ir) <= sentinel.MAX_IR and len(obj) <= sentinel.MAX_OBJECT
                and (source is None or len(source) <= sentinel.MAX_SOURCE), "input exceeds profile bound")
        r.update(ir_sha256=digest(ir), object_sha256=digest(obj))
        entries = parse_module(ir, name)
        kind, expected, span = entries[name]
        if source is not None:
            require(span[1] <= len(source), "selected source span exceeds snapshot")
            r["source_sha256"] = digest(source)
        code, offset = function_bytes(obj, entries, name)
        checked = verify(code, expected)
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
        r.update(source_sha256=digest(source), ir_sha256=digest(ir), object_sha256=digest(obj), compiler_sha256=digest(compiler))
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
