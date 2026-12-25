# Sentinel L5 — ordered signed i64 conditional machine leaves (experimental)

Profiles `dur3-l5-ir8-ordered-select-macho-arm64-v1` and
`dur3-l5-ir8-ordered-select-elf-x86_64-v1` independently admit exactly a
selected canonical IR8 function with two signed i64 arguments, comparison
`lt/le/gt/ge`, `brfalse 6`, true arm returning argument zero and false arm
returning argument one. Other admitted named functions must have the same
shape, except mandatory trivial `int main(){return 0;}`. No selected main,
equality, changed control destination, calls, locals, reversed arms,
noncanonical spelling, arbitrary inputs, recursive or unbounded CFG.
This is a min/max-like leaf profile, not a generic branch proof.

The input function's canonical typed IR is inspected independently from LLVM.
ARM64 exact selected interval:

* CMP X0, X1: flags from signed 64-bit subtraction; no arithmetic trap.
* CSEL X8,X0,X1,condition for LT/LE/GT/GE uses signed N,V,Z comparison.
* MOV W0,WZR zeros x0 without changing selected x8 or output register x2.
* STR X8,[X2] and RET: exactly one 8-byte write and zero status.

SysV x86-64 selected interval:

* CMP RDI,RSI: flags from 64-bit subtraction.
* Inverse signed Jcc rel8=6: next instruction starts at byte 5 and false
  target is byte 11, first instruction of the false arm, within the full
  17-byte selected symbol. True path is at byte 5.
* True arm MOV [RDX],RDI; XOR EAX,EAX; RET. False arm MOV [RDX],RSI; XOR
  EAX,EAX; RET. Thus paths write exactly the appropriate argument and
  return, without entering the opposite arm. No text relocation allowed.

Exact machine words/bytes, declared inventory, selected size, and canonical
unwind metadata/relocation envelopes must match. ELF uses strict common
CIE/FDE validator; Mach-O uses strict common compact-unwind metadata gate.
Nonselected machine instruction semantics, alignment gaps, linker behavior,
unwind semantics, source correctness, data/address validity, interrupts,
memory safety beyond ABI assumptions, fuel/trace and whole-program correctness
are not proved. Assumptions: valid ABI inputs, return stack/address, aligned
writable 8-byte result pointer disjoint from code and live return stack.
No actual ARM hardware execution is claimed. No general certificate.

Direct standalone (the object is data, never executed by the checker):

    python3 tools/genesis/sentinel/sentinel_typed_ordered_select.py input.durir output.o lt --target x86_64-linux

Integrated report (explicit trusted compiler hash is required):

    python3 tools/genesis/sentinel/sentinel_typed_report.py input.dur --compiler /trusted/dur-genesis \
      --compiler-sha256 EXACT_SHA256 --function lt --object output.o \
      --machine-profile x86-i64-ordered-select

Use `arm64-i64-ordered-select` for macOS Mach-O. Report status VERIFIED means
only this selected profile passed; certified=false, certificate=null.
Focused tests compare exact outputs of genuine LLVM19 for both targets,
refuse all 1,184 selected instruction bit mutations and every truncated
object prefix, cross-target objects and malformed IR, and check 324 signed
input pairs across all four operators with actual Linux x64 and original VM
plus independent mathematical oracle. The ARM flag interpretation test is
not an emulator/native execution. Trusted fixtures only are run.
