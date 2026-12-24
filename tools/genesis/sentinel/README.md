# Sentinel: one bounded machine check

Run from the repository root:

```sh
python3 tools/genesis/sentinel/sentinel.py program.durir program.o identity --source program.dur
python3 -m unittest discover -s tools/genesis/sentinel -p 'test_*.py'
```

This prototype does not disassemble arbitrary executables, execute the object, or call the compiler. `VERIFIED_LEAF` means: **for every argument bit pattern**, at entry to the selected function with the documented ABI, the inspected straight-line ARM64 instructions return status 0 and write the specified argument or constant to the output, without other memory writes. The checker uses symbolic argument identities and 64-bit constants, not example input values.

**Assumptions:** baseline little-endian ARM64; a valid ordinary call (including return register); the final argument is a valid, aligned, writable, non-code i64 pointer. At most seven signed i64 inputs, no stack arguments. It inspects only a regular pure-instruction section without relocations of a thin ARM64 Mach-O object and a single ordinary external definition. The build toolchain, caller, loader, later linking, and deployment are outside scope. A malformed container is not certified as loadable. No statement about other functions, metadata, or unexecuted trailing bytes. Symbols are accepted only from the object table, not by guessing a byte pattern.

**Why a passing check is meaningful:** at entry each known register denotes exactly an input or the output pointer. The supported register copies and immediate operations preserve these symbolic meanings. The only memory operation permitted is a single 8-byte write to the unmodified output address. Returning requires this value to equal the requested IR result and the low 32 bits of x0 to equal zero. Callee-preserved registers, SP, flags, and LR cannot be modified by the accepted trace. The proof is conditional on this hand-written decoder and the ARM instruction/ABI model; it is not a mechanized proof of the checker itself.

**Limits:** selects one `arg` or `const` IR leaf. Overflowing arithmetic, branches, calls, loads and unfamiliar instructions are `UNVERIFIED`, not “compiler error” or “unsafe”. The only return allowed is RET X30; at most 32 instructions are interpreted. No M5 execution is implied. Other architectures/object formats fail closed. No `--certified` flag.

JSON includes the full object and IR SHA-256, function, profile, byte range (or offending instruction offset when known), and the IR-supplied source span. Optional source SHA-256 identifies the supplied bytes, **not** a proof of source-to-IR correspondence; use the compiler's canonical lowering for that pair. The diagnostic of a mismatching stored value points at the store, not necessarily its producing instruction. Script status is 0 for the bounded success, 2 for an unsupported or unproven pair.

Tests include a real LLVM 19.1 cross-compiled object (`fixtures/llvm19-macos-arm64.o.b64`, reference LLVM IR alongside), machine word mutations, relocation rejection, and truncated object cases. Example fixture IR (other symbols need not be checked):

```
DURIR 1 i64-checked
fn answer 10 12
const 42
end
fn identity 22 23 x
arg 0
end
fn main 30 31
const 0
end
```

The separate pinned `fixtures/profile.dur` / `.durir` / `.macho.b64` set was generated end to end using the Genesis compiler, followed by LLVM 19.1.7 `opt -passes=verify -disable-output` and `llc -O2 -filetype=obj` targeting arm64-macos. It contains two verified leaves and one unsupported function (`cube`). To regenerate, run `dur-genesis ir fixtures/profile.dur` and `dur-genesis llvm fixtures/profile.dur --target arm64-macos`, saving stdout as IR and LLVM IR, then assemble with the commands above. Different LLVM versions may emit different instruction sequences.

Input boundary: supply a module admitted by the Genesis frontend. Sentinel performs separate structural, operand, stack, bounds and symbol checks to interpret the leaf, not a second full source-language front end (e.g. it does not duplicate the language's builtin/reserved-name registry). A success is not a certificate that the entire module is legal DUR.

Resource bounds: the CLI opens regular files only and reads at most its configured limit plus one byte (IR 256 KiB, object 16 MiB, source 64 KiB); further caps limit load commands (1,024), sections (256), symbol entries (32,768), and individual symbol names (1,024 bytes). Unsupported sizes and I/O errors return structured UNVERIFIED, without hashes for inputs that were not fully accepted/read. The in-memory check also enforces byte-size limits before hashing. These are engineering limits, not a security guarantee for arbitrary malicious input.
