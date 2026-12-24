# ADR 0237 — Genesis bounded metadata-free source import

Status: experimental, independent of the frozen DUR 2.x profiles.

## Decision

`dur-genesis import-source FILE --from c|rust` is a separate, opt-in adapter. It parses source without executing it or invoking a foreign compiler, renders editable DUR, and checks admission with the actual Genesis frontend. It does not need `.durir`. The original `import ... --ir` route retains exact canonical-byte verification; it is not silently relaxed. Input must be a regular UTF-8 file of at most 65,536 bytes; output is bounded and does not overwrite existing files.

The initial language intersection is pure signed 64-bit scalar functions, immutable local bindings, calls in the admitted acyclic graph, and the admitted terminal conditional. Each language parser rejects constructs outside its documented grammar, including external effects, arbitrary macros, pointers/references, mutable assignments, arbitrary casts, foreign imports and loops. This is intentionally not full C/Rust or a C preprocessor. A successful import means the DUR program passes Genesis admission, not that it reproduces all behavior of arbitrary foreign source.

C ordinary signed addition, subtraction, multiplication and negation are only comparable on *defined* input executions; overflow is undefined by C. Genesis explicitly strengthens the translated operations to checked i64 and traps on overflow. It does not claim that a compiled C program traps, or that UB paths are equivalent. No observable side effects may be imported. The restricted C literal grammar must avoid accidental unsigned/promoted expression semantics; unsupported or ambiguous cases fail closed.

Rust conversion admits explicit checked arithmetic and unwrap (panic on failure) within the restricted grammar; it compares returned i64 values or arithmetic failure, not panic payloads, machine behavior, language runtime or release/wrapping semantics. Ordinary overflowing Rust arithmetic is not silently rewritten. Neither importer supports a general linker, ABI, library mapping or binary decompilation.

## Verification

Re-admit the generated DUR; test edited source, defined/overflow boundary inputs, cap and rejection cases, preservation of canonical import, native fixture comparisons, deterministic VM and no-clobber behavior. Independent differential reports are bounded observations, not proofs. Each adapter may be extended only with explicit grammar/semantics and tests.
