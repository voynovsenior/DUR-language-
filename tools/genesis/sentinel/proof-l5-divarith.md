# Checked signed division/remainder with add/sub (Phase79)

Separate selected-object L5 profiles arm64-i64-checked-divarith (ARM64
Mach-O) and x86-i64-checked-divarith (Linux x64 ELF) qualify exactly eight
pure signed i64 IR8 three-input expressions:
(a/b)+c, (a/b)-c, (a+b)/c, (a-b)/c,
(a%b)+c, (a%b)-c, (a+b)%c, (a-b)%c.
The module must consist of trivial main and functions matching these
shapes. The existing shift profiles and their admission remain separate.

The independent decoder checks complete exact selected instruction and
object metadata boundaries, including symbol inventory and ranges, and
actual decoded symbolic paths. ARM checks ADDS/SUBS exact ordered
operands and V branch, signed division guards via CCMN/CSET/CBZ/TBNZ/CBNZ,
SDIV and matching MSUB remainder expression. x64 checks ADD/SUB actual
register operands (including REX.R source extension to R8) and OF branch,
XOR(MIN)/NOT/OR/SETE partial register TEST guard, exact CQO signed
dividend and IDIV quotient RAX/remainder RDX. Each divisor zero and
MIN/-1 guard uses the same expressions as the executed division.
Remainder on MIN/-1 traps per DUR even though deleted mathematical
remainder would be zero. Branches may use the actual shared backwards
failure return, but must be instruction-aligned and acyclic. Exact
pointer provenance and status register are checked on all paths.

The ADD/SUB overflow guard must occur first when arithmetic precedes
division, before any division predicate. When division/remainder is
first, zero and MIN/-1 failures take precedence over later arithmetic.
The exact signed arithmetic and quotient/remainder expressions are
preserved, with four complete paths for every shape: three failure
paths and one success. All failures return status1 and write nothing;
success returns status0 and one store to original ABI output pointer.
Native ABI shares failure status; VM first fault kind and PC are tested
but separate native fault categories are not claimed.

Six actual pinned Z3 UNSAT queries independently establish:
* ADD and SUB low64 and signed overflow rules versus 65-bit widened
  signed references;
* equivalence of both decoded division guard expressions to MIN/-1;
* CQO exact sign-extended dividend;
* signed quotient representability under mathematically justified
  quotient magnitude bounds from truncation toward zero;
* signed remainder representability, low-word MSUB identity and sign
  under exact quotient-product magnitude bounds.
ISA signed division/remainder semantics and exact decoded matching
operand identities are explicit premises. No physical nonlinear
divider/multiplier hardware proof. Complete path and expression identity
composes these universal operation lemmas; no whole program certificate.

Actual LLVM19.1.7 object SHA-256:
* ARM64 Mach-O a84af0204c816006de5f9d7c825581b8d963c71f360b2d288b2c8c2655cc0f3f
* x64 ELF e4ba3f84ffb57ee96940791c465d91b5475a2675d52d70862c18b4f795ed2cc0

Tests regenerate exact actual objects and canonical IR; reject 7808
selected single-bit instruction mutants and complete object truncations,
cross-target/IR/profile changes. Independent decoder controls bypass the
exact-byte verifier and reject ADD/SUB substitution, changed overflow
polarity, invalid pointer, mismatched division operands/guards, wrong
remainder source/quotient and cycles. 1792 actual Linux x64 and original
VM observations compare independent signed math/truncation/remainder,
all first fault kinds and instruction PCs and unchanged native canary.
A valid return address, stack and writable aligned output disjoint from
code and live stack are assumptions. No proof of source correctness,
linked code, unwind semantics, native ARM execution, VM fuel/trace,
other symbols, whole-program proof or certificate.
