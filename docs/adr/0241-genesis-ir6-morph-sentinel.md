# ADR 0241 — IR6 source import and direct ARM64 templates

Status: experimental, independent of legacy DUR. No stable certification.

## Bounded source import

Extend ADR 0237 only for scalar bitwise operators. C supports `&`, `^`, `|`, `~` using actual C binding order: unary > multiplicative > additive > relational > equality > bit-and > bit-xor > bit-or. Comparisons are terminal branch conditions only; conversion of C comparison results to integers is rejected rather than silently translated. C targets assume two's-complement signed 64-bit `int64_t` and signed 32-bit `int`. Admitted decimal literals fitting i32 retain their exact i32 intermediate type for literal-only expressions. Reject any undefined i32 overflow/division, even in a subtree later widened to i64. Sign extension commutes with these bitwise operations, so their i64 representations preserve the admitted i32 value. Wider signed decimal values and named i64 bindings use checked i64 semantics. The equivalence claim covers defined C executions, not C undefined behavior or native trap equivalence. No shifts, unsigned suffixes/casts, refs, pointers, compound mutation, short-circuit logical ops, or a full C preprocessor.

Rust admits `!`, `&`, `^`, `|`, with postfix checked methods before unary and bitwise operators before terminal comparisons. Operands are i64; literals remain explicitly suffixed, negative receivers require parentheses, ordinary arithmetic and boolean bitwise operations are not admitted. Both adapters lower into Genesis and reject unsupported source. The metadata-backed canonical importer still compares exact bytes and never executes foreign input.

## Independent machine template

Four selected 16-byte ARM64 Mach-O object leaf intervals (AND, ORR, EOR, ORN/MVN) may return VERIFIED_LEAF if the complete four-word template, limited IR6 module grammar, symbol and zero-relocation checks pass. Under the documented valid-caller assumptions each first instruction computes the required total 64-bit operation, status is zero, one aligned output store occurs and the only path returns. The exact proof argument and TCB are in [proof-bitwise.md](../../tools/genesis/sentinel/proof-bitwise.md). Unknown encodings/expressions and whole-program IR6 remain UNVERIFIED. Source lowering replay only binds artifacts, not independent frontend proof. No instruction checker proof of itself, x86-64, linker/loader, whole programs, or arbitrary optimization proof is claimed.

## Studio and Trinity

Live Morph is a read-only target preview driven by real local Genesis CLI, using bounded unsaved buffer input and only C/Rust/Python export. No project conversion or bidirectional editing, generated code execution, or packaged Studio release. Trinity compares VM, language exports, native host LLVM and source-import/recovery routes on finite trusted fixtures; it must distinguish expected traps and deliberate mutants. Finite tests are not mathematical verification.
