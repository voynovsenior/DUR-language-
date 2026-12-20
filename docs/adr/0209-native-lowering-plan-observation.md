# ADR 0209: report ordinary native lowering decisions without building binaries

`dur-next plan-native-json FILE.dur` and
`dur-next package plan-native-json DIR` are development tooling. They use
the actual ordinary checker and the same bounded verified-IR selection
routine as the Rust renderer, without emitting Rust, invoking a host
toolchain, producing a binary or executing source code. C ABI, direct
C11/assembly emission and deterministic wire profiles are not inspected.

The schema-1 JSON envelope has `schema`, `report` (the normal checked
diagnostic), and `functions` (an ordered array, or null on error).
The entries cover the ordinary top-level function bodies considered by the
scalar selector, not separately emitted trait implementation methods.
Functions use compiler identities, which are unique within the input
and may include encoded scoped names; these are neither stable ABI
symbols nor a source spelling contract. Each entry has `name`,
`lowering` (`verified-ir` or `checked-ast`), and `reason` (null or a short
reason code). Fallbacks distinguish unsupported signature/body/tuple,
aggregate projection cap and exhaustion of the shared verification work
budget. The latter also covers remaining functions not considered after
the budget stopped selection. A real verification failure is a nonzero
exit with a `native-ir` diagnostic, not a successful fallback.

An observation is not release acceptance evidence, a performance
measurement, or a claim that one renderer is faster.
