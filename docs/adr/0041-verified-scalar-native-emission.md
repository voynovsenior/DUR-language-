# ADR 0041: generate native scalar executables from verified typed IR

Status: bounded native deterministic profile. This extends the verification
projection in [ADR 0037](0037-native-scalar-flow-verifier.md); it is not a
general back end or a new on-disk executable format.

## Pipeline

The deterministic CLI loads one linked project, then applies the existing
type, ownership and effect checks. Checked int/bool functions lower to blocks
containing concrete constants, local reads/writes, checked arithmetic, calls,
branches, returns, and explicit budget ticks. Verification proves type-correct
operand stacks and calls, initialized reads, valid exits, and equal input
stack shapes on all edges. The graph remaining after removing metered blocks
must not contain a cycle; the function-entry call guard covers recursion.

Deterministic emission consumes the resulting verified artifact, not the
source AST. Each block becomes regular Rust statements and each branch passes
any live expression values in a Rust enum variant with a typed payload. A
branch therefore cannot swap in untyped values. Local stores take verified
types, and the renderer uses only compiler-generated numerical identifiers.
Rust compiling and linking the result produces a native host executable; the
result neither runs a bytecode interpreter nor uses a dynamic operand stack.

The generated code evaluates operands and call arguments left to right, and
untaken logical right operands do not run. It preserves the checked integer
operations, per-statement tick, per-loop-test tick and function-entry budget
and depth charges of ADR 0031. Moving between blocks has no additional fuel
charge. This is the native statement budget only, not the DUR2/DUR3 VM tariff.

## Public entry points and scope

`dur-next check-deterministic` verifies without running a native toolchain.
`emit-rust-deterministic` renders the verified blocks without building.
`build-deterministic`, `run-deterministic`, and their package variants compile
that same emitted code with the existing host Cargo pipeline. Admission or
verification failure in any deterministic command is an error, never a
silent fallback. The ordinary commands used the checked AST in this increment; see
[ADR 0069](0069-shared-scalar-native-ir.md) for the later mixed backend.
C ABI, freestanding, DUR2, and DUR3 are unchanged.

```sh
dur-next check-deterministic examples/deterministic-ledger214/main.dur
dur-next emit-rust-deterministic examples/deterministic-ledger214/main.dur > ledger.rs
dur-next package run-deterministic --profile speed examples/deterministic-ledger214
```

The emitted source now has `DurBlock` variants; it is not promised to be
byte-identical to earlier compiler releases. Existing native backend outputs
and traps should agree on admitted programs; builds still trust the host
toolchain. Branch-heavy code can generate more Rust text; no build-time or
runtime speedup is claimed. The verifier is not a formal equivalence proof,
general heap/ABI compiler, or consensus certification.
