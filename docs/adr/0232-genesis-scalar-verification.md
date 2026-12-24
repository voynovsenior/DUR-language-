# ADR 0232: Genesis scalar v1 is a separate, checked profile

Status: experimental profile specification. Scope: the experimental Genesis commands only.
This does not revise the DUR2/DUR3 VM, existing source or release formats, or announce a stable language release.

## Observable contract

A module contains named scalar functions. A supported function's observable outcome is either a signed 64-bit value or an arithmetic overflow trap. An expression reads only its formal arguments and constants. It has no heap, I/O, host calls, persistent state or entropy. Subexpressions are evaluated left-to-right before their enclosing operation. Genesis postfix IR has Arg, Const, Add, Sub, Mul and Neg. A binary operation takes the lower stack entry as its left operand. Evaluation must finish with exactly one value. A well-formed function has valid argument indices and cannot underflow its evaluation stack. A backend must reject unsupported input rather than silently erase code. This scalar profile is not the full DUR frontend.

Arithmetic is the mathematical integer operation followed **at that operation** by a signed-64 range check. The first out-of-range intermediate traps even if the final mathematical result would fit: for x = 9223372036854775807, (x + 1) - 1 traps. Negating the minimum traps. There is no wrap, saturate, implementation-defined C signed overflow, or release-mode exception. No implicit widening changes the points at which overflow is observed. A variable binding or stored pointer cannot be introduced into the public language by inference from this ADR.

At the Turbo C ABI the final argument is a caller-provided aligned writable pointer to one i64. Successful return: status 0 and exactly the result in that slot. Overflow: status 1 and its previous contents unchanged. A bogus pointer violates the caller contract; the profile does not validate foreign pointers. Other exports may wrap the outcome differently (e.g. Option in Rust); compare *the value or trap*, not container layouts or identical bytes of executables. A command-line wrapper's I/O is outside the pure function. Unsupported operations and invalid IR are compilation/validation errors, not arithmetic traps.

## Evidence is property-specific

* A source or IR acceptance check validates only the specified subset and invariants.
* Cross-running generated programs can demonstrate agreement on tested inputs, not every input.
* A disagreement with a valid expected value is a failure; a missing tool, unsupported instruction, exceeded checking budget, or insufficient proof is **unverified**, never a pass or itself a counterexample.
* A proof covering a machine subset must name its exact architecture, verified instructions/artifact, entry/exit semantics, assumptions, and claimed property. It does not cover the linker, arbitrary optimized output, system libraries, host, or all memory safety. An exact-code/template match is evidence for that template, not general verification of LLVM or a proof of the entire compiler.
* Possible future L1 Source, L2 Memory, L3 Logic, L4 IR, L5 Machine are *kinds* of obligations. Checking one does not confer any other. Always report excluded and unverified obligations, separately from tests. No blanket “certified build” stamp for a differential-test pass.

This contract is intentionally narrower than a cross-language object model. General state, effectful calls and allocation all require separate ADRs before Morph, Trinity or Sentinel may claim equivalent behavior for them.
