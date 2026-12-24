# L4 independent bounded neutral-identity equivalence

Report profile: `dur3-l4-neutral-identities-v1`. Implemented in
`verify_ir_equivalence.py`. This is a proof by a deliberately small
set of validated IR-expression rewrites, **not an optimizer**, proof
assistant certificate, formal verification of compiler source lowering,
LLVM optimizations, native machine code, linking, or whole programs.

## Admission

Each input is independently parsed as canonical ASCII DURIR 1–7 with
bounded size, sorted unique names, canonical numbers, valid source
spans, signed i64 operands and checked stack structure. A named selected
function may have 0–16 positional i64 input arguments and at most
4096 operations. The only other declaration allowed is a nullary main
with exactly `const 0`. Selecting main instead requires a single
function module. There are no calls, local bindings, branches, explicit
returns or non-expression operations. Supported arithmetic/bitwise
operators are checked add/sub/mul/neg/div/rem/shl/shr and total bitwise
AND/OR/XOR/NOT. Input signatures must have the same arity; names of
parameters are irrelevant to positional ABI. Canonical feature headers
are checked. IR2–4 headers are recognized but their required
call/local/branch shapes are unsupported in this narrow expression
module, hence UNKNOWN.

The input trust boundary is the independently parsed IR expression.
Optionally the tool takes an explicitly trusted local compiler plus
both source paths. It snapshots that compiler and each source once,
then independently replays each canonical lowering; both exact IR
byte matches are required before producing a positive result. This
is source provenance, not a second frontend correctness proof.
Untrusted executables should never be supplied to source replay.

## Algebra and preservation of arithmetic faults

Interpret the expression as an eager ordered pure computation. Each
binary operator evaluates its left expression and then its right
expression; a trap stops execution immediately. An operation that
receives two returned i64 values follows the checked IR1–7 semantics.
Our proof preserves the value when well-defined or the **first
arithmetic trap category** (overflow, division by zero, invalid shift).
It does not preserve the location of that trap, operation count,
fuel exhaustion, trace, intermediate states or runtime costs.

The only admitted identities are below. The constant operand must
already be represented by an actual literal in the partially normalized
ordered expression. Its evaluation is total and does not have observable
effects in the scoped semantics. No rewrite eliminates the nonconstant
operand, regardless of its potential to trap.

| Rewrite | Why the removed operation cannot trap |
| --- | --- |
| x + 0, 0 + x → x | Signed i64 addition with zero always representable |
| x - 0 → x | Signed i64 subtraction by zero always representable |
| x * 1, 1 * x → x | Signed i64 multiplication by one always representable |
| x / 1 → x | Nonzero divisor and no MIN/-1 case, exact quotient |
| x & -1, -1 & x → x | All-ones two's-complement mask; total bitwise op |
| x OR 0, 0 OR x → x | All-zero neutral mask; total bitwise op |
| x XOR 0, 0 XOR x → x | All-zero neutral mask; total bitwise op |
| x << 0, x >> 0 → x | Valid zero count, no lost bits/overflow |

A source expression spelled `-1` may lower as `const 1; neg`;
this limited checker does not fold that expression to a literal, so
a proof may remain UNKNOWN. Direct canonical `const -1` is supported.
No rule relies on compiler constant folding.

For any rule above, if x traps, evaluation of the literal (before or
after x) cannot introduce an earlier arithmetic fault. The original
ordered computation traps in x with the same category as the replacement.
If x returns, the literal also returns and the neutral operator returns x's
value for all signed i64 bit patterns. Thus each identity preserves the
specified observation. Normalization of nested expressions preserves this
property by structural induction. If a previously normalized subtree is
a literal, its equivalence to that literal already establishes that
the discarded subtree is total in the scoped semantics.

All other operators are retained with their **original ordered operands**.
There is no commutation, reassociation, general constant folding,
distributivity or dead-expression elimination. In particular x*0,
0/x, x-x, x^x and swapping two potentially trapping operands are not
rewritten. Example: (1/x)*0 cannot safely become 0 because x=0
causes a trap before multiplication.

## Equality of normalized expressions

The checker iteratively normalizes postfix operations in a shared
expression arena. Each node ID is interned from an exact tuple of
operator and ordered child IDs (or literal/argument identity).
Interning is structural representation only, not common-subexpression
elimination: repeated operand edges represent repeated evaluations.
Equal normalized root IDs imply identical ordered expression trees.
The comparison is exact node equality, not digest or finite example
equality. Normal-form SHA-256 in the report is reproducibility evidence
for the expanded ordered postfix representation, not a cryptographic
shortcut to equivalence. There is no recursive Python tree walk;
the operation bound limits normalization and serialization.

Equal ordered trees have identical value/first-arithmetic-trap behavior
by deterministic semantics and strict evaluation order. Combining the
neutral-identity theorem with this tree equality establishes equivalence
of the admitted input expressions for **all** positional input values.
The interpreter's arithmetic semantics, this proof argument, bounded
parser and normalizer implementation and Python runtime are in the TCB.
This is not a comprehensive or mechanized correctness proof of the tool.

## Controls

The six dedicated test groups cover all listed identities including
direct all-ones literal, cross-version forms, nested potentially trapping
operands, exact trap-order preservation restrictions, no commutation or
reassociation, arity/scope changes, malformed headers/spans/operands,
unsupported operations and the 4096-operation depth boundary. Real
compiler lowering and exact source replay were exercised on identity
chains, a preserved possibly trapping division and a zero shift.
Changed source and mismatched IR are refused; CLI success is exit 0
only for the verified result. An unsupported or differing expression
produces UNKNOWN, never a proof of inequivalence. These tests are
finite controls; the all-input argument above is what justifies the
limited positive equivalence result.

## Phase30: canonical typed IR8 signed i64 expression (profile v2)

The same ordered identity argument now independently admits a pure typed
IR8 signed-i64 leaf, with exactly typed i64 parameters/result and exactly
one terminal return, operation count including return <=4096, and the same
one-function main or selected-function-plus-trivial-main inventory. It
rejects Bool, branches, calls, locals, mixed legacy/typed comparisons,
unknown instructions, missing/extra return and noncanonical data. The
admitted arithmetic and trap semantics are those of signed checked i64
as explicit in IR8; no transformation introduces/drops a nonliteral
operand, changes order, or turns a potentially faulting operation into a
literal. Normal forms are compared by exact structural identity, not hashes
or samples. A selected equivalent typed pair is labeled
`dur3-l4-ir8-neutral-identities-v2`. Source replay optionally invokes the
trusted snapshot as `typed ir` on both immutable source snapshots, with the
same time/size/process bounds as legacy replay; exact bytes required before
any proof. This establishes only the selected returned value or first
arithmetic trap category for every i64 input under the specified semantics,
not source compiler correctness, native code, fuel, ABI or whole program.
