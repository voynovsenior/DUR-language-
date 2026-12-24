# L5 exact signed i64 comparison leaves on SysV AMD64 ELF

The independent profile `dur3-l5-ir8-i64-bool-comparison-elf-x86_64-v1` admits an inventory of up to the existing ELF leaf count bound, each nonmain function exactly two typed signed i64 positional inputs, three operations (arg 0, arg 1, one of eq/ne/lt/le/gt/ge) then ret. Main must be the exact trivial nullary int zero function; it is not itself certified by this profile. No local values, calls, arbitrary branches, Bool inputs, composed conditions, native port claims or unsupported arithmetic.

For an ABI-conforming call, RDI=a and RSI=b contain arbitrary 64-bit two's-complement values, RDX is a valid writable byte disjoint from live return stack/code, and RSP points to the valid return address. Normal single-thread instruction semantics are assumed (no external memory faults, interrupts altering state, or concurrent corruption). Only the exact nine-byte symbol pattern is admitted:

    48 39 f7       CMP RDI, RSI
    0f cc 02       SETcc byte ptr [RDX]
    31 c0          XOR EAX, EAX
    c3             RET

CMP sets flags as subtraction a-b modulo 2^64, without altering inputs. ZF=1 iff all 64 bits agree; SF XOR OF=1 iff signed(a)<signed(b): without signed overflow the sign of the difference suffices, and overflow inverts that sign. Thus TEST condition truth is:

|IR|cc|condition|
|---|---|---|
|eq|94|ZF|
|ne|95|!ZF|
|lt|9c|SF XOR OF|
|ge|9d|!(SF XOR OF)|
|le|9e|ZF OR (SF XOR OF)|
|gt|9f|!ZF AND !(SF XOR OF)|

SETcc stores exactly a canonical single 0 or 1 byte and does not change flags. XOR EAX,EAX sets the whole RAX to zero, the status success. RET follows the ABI return stack. There are no additional machine instructions in the selected symbol, no hidden memory dependencies, no other memory writes from the function (RET reads stack), no branch to an unverified tail. Modified caller-save flags/registers are permitted by SysV; nonvolatile registers are untouched. This argument covers all signed 64-bit inputs, not merely the test grid.

The already independent strict ELF parser checks exact architecture, relocation layout, symbols, complete sizes and disjoint intervals; no text relocation is permitted. It is intentionally reused, not replaced with disassembler text matching. Other symbol bytes, inter-symbol alignment, unwind semantics, linkage and execution environment are outside proof. Correctness is relative to the architecture semantics, calling convention and checked exact IR, not a proof of source/compiler or linked binary. The optional trusted compiler replay binds source and IR hashes only; no proof certificate is produced.

Actual Linux LLVM 19.1.7 fixture `typed-cmp.elf.b64` decodes to 1336 bytes, SHA-256 df3b14212d8ef6ec617a78949a1fb6fb5b02329da5674ffac3274b72d2a7c72f. Six selected 9-byte leaves, 432 one-bit selected mutations, 8016 truncated-object prefixes, ELF-header/section metadata corruption, IR comparison semantic mutations and malformed instructions fail closed. Only pinned, authored object is executed. A C harness tests 486 signed comparison cases including extrema and zero, checks status/canonical byte and adjacent-byte canaries, and compares each case to original typed VM. Tests corroborate the hand-checked instruction semantics; they are not the formal argument.
