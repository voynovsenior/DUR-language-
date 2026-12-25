# Checked signed remainder and shifts (Phase78)

Separate selected-object L5 profiles arm64-i64-checked-remshift (ARM64
Mach-O) and x86-i64-checked-remshift (Linux x64 ELF) qualify exactly
four pure signed i64 IR8 three-input expressions:
(a%b)<<c, (a%b)>>c, (a<<b)%c, (a>>b)%c. Other symbols must be trivial
main or complete functions of those four admitted shapes. Division
continues to use its original separate profile and scope.

The actual emitted LLVM19.1.7 remainder lowering retains the guarded
signed division's exact zero-divisor and MIN/-1 predicates. DUR traps
on MIN%-1 rather than treating it as a valid zero remainder. The
independent decoder checks actual ARM CCMN/CSET/CBZ/TBNZ/CBNZ and x64
XOR(MIN)/NOT/OR/SETE partial-register/TEST predicates with exact operand
identities; signed SDIV/IDIV is executed only once both guards succeeded.
In ARM, SDIV first calculates the exact guarded quotient, then MSUB
computes low64(original dividend - quotient*divisor). The decoder
verifies the actual MSUB fields (including accumulator), original
dividend, same divisor, and exact matching quotient provenance. It
rejects a different source or unsigned/replaced instruction.
In x64, CQO supplies the exact sign-extended dividend before IDIV;
RDX's signed remainder is tracked distinctly from RAX quotient. The
expected result requires actual remainder provenance, not quotient.
The full count guard, same-count arithmetic reverse overflow check,
ABI original output pointer and result-register/status provenance,
all decoded branches (including actual acyclic backwards fault branches)
and complete selected instruction extent are checked. Strict object
metadata, relocation, symbol inventory and exact byte checks remain
mandatory.

Remainder-before-shift on ARM may delay SDIV/MSUB until after valid
count; once zero/MIN/-1 guards succeeded, the pure remainder calculation
is total. The proof compares first-fault guard order and exact
expressions, not physical computation or VM fuel/trace. A fault in
remainder must precede invalid subsequent shift count; if shift comes
first its failure suppresses remainder predicates. Five paths for left
shift, four for right shift, all failures status1/no-store and success
status0/one original-pointer store. Native ABI does not encode separate
fault categories.

69 actual pinned Z3 UNSAT queries include 64 fixed valid-count widened
shift lemmas, full count masking guard, both zero/MIN/-1 predicate
encodings, CQO sign extension, signed quotient representability under
abstract magnitude bounds, and one additional independent 65-bit
signed remainder projection lemma. For nonzero divisor and truncation
toward zero, q follows the sign of a/b and |q*b|<=|a|; q*b has dividend
sign when nonzero. Therefore both exact q*b and a-q*b fit signed i64.
The Z3 lemma over all abstract product magnitudes <=|a| proves
product representability, low-word subtraction equivalence to widened
remainder, exact remainder magnitude and matching dividend sign
(nonzero). The magnitude premises follow from Euclidean integer
magnitude division; explicit ISA signed quotient/remainder semantics
and exact same-operand decoding connect the abstract product to MSUB.
No bit-blasted nonlinear divider/multiplier hardware proof is claimed.
The ordered symbolic paths compose these lemmas.

Actual object SHA-256:
* ARM64 Mach-O 972c6ee29dab93c1d46caa9d5d7b4963e9384ae04a55758f36d8c6d788746fc9
* x64 ELF 7102494be33f0b19bbd6c081dd8769ff81cfdfb1b9c4ead6543b468947e4e84a

Tests regenerate exact actual objects and canonical IR; reject 4864
selected single-bit instruction mutants and complete object truncations,
cross-target/IR/profile changes. Independent decoder controls bypass the
template verifier and reject wrong remainder divisor, quotient rather
than remainder, changed predicate/flags/count/reversal, CQO, result
pointer and a cycle replacing actual acyclic fault branch. 1184 actual
Linux x64 and original VM observations (including all signs of
nonintegral quotient and corresponding signed remainder) compared
against independent Python truncation and exact product/subtraction,
checking first fault category and VM PC and unchanged native canary.
Valid stack, return address, writable aligned output disjoint from code
and live stack are assumptions. No actual ARM execution, source
correctness, linked code, unwind semantics, other symbols, whole-program
proof or certificate.
