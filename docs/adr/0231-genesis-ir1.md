# ADR 0231: Genesis IR1 (experimental)
IR1 is an opt-in interchange format, not a change to the 2.1.5 language, DVM,
suite version or release criteria. The initial import calls the DUR Next parser,
type/ownership checker and deterministic scalar-CFG verifier. The checked AST,
which retains diagnostic spans and parameter names, supplies the interchange
projection. The projection independently rejects declarations outside its profile.

One UTF-8 input file; ordinary non-generic functions with signed 64-bit int
parameters/results and exactly one return expression per body. Integer
constants, parameters, unary minus and binary +, -, * only. The main entry is
int main(). No library calls, data declarations, local bindings or branches.
Both main and helpers must pass admission, even unused helpers. Explicit pure
annotation is optional since no effectful expression is representable.

Canonical bytes are ASCII, exact single spaces, lines terminated with LF,
including the last line. Header: DURIR 1 i64-checked. Then one or more
functions in ascending bytewise name order. Header of each: fn NAME START END,
followed on that line by zero or more parameter names in source order. START,
END are half-open UTF-8 byte offsets of the return expression, relative to the
single source passed to lower (not machine instruction locations). The wire
format does not attest that metadata correspond to an external source file.
Postfix body lines are const I, arg N, add, sub, mul, neg; end closes a function.
All numbers canonical decimal, arguments zero-based. Binary ops pop rhs then
lhs, evaluating children from left to right. Checked signed overflow traps,
including i64::MIN negation: do not wrap and do not assume undefined behavior.
Stack underflow and any final depth other than one are invalid.

Implementation limits: 64 KiB source, 256 KiB serialized IR, 128 functions,
16 parameters per function, 128-byte ASCII names, 4096 ops per function; no
unsupported feature may silently disappear. Canonicalization sorts functions;
parameter order and instruction order are semantically significant. The module
is an owned Rust data model, so programmatically constructed data must pass
validate() before backend use. Decoding validates both grammar and structure.
Independent target checks are separate work: no equivalence claim for full DUR,
full machine code, source regeneration, debug metadata or unsigned arithmetic.
