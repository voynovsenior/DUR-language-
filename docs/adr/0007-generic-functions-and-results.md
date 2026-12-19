# ADR 0007: inferred generic functions and concrete recoverable results

**Status:** accepted for the DUR Next 1.4 development branch. This is a readiness increment, not a stable 1.4 language, ABI, or release decision. Local package selection complements the flat imports in ADR 0006. Host permissions remain as in ADR 0005.

## Generic functions

A function may declare 1–8 distinct type parameters after its name, for example `T identity<T>(T value) { return value; }`. Each declared type parameter shall also occur **directly** as a formal input type. A return type, surrounding assignment, or a nested type occurrence cannot provide the missing inference. The entry function retains its non-generic signed-64-bit integer signature.

At a call, bind each type parameter to its corresponding argument type; multiple arguments for the same parameter must agree. Ordinary calls infer all type arguments. [ADR 0123](0123-explicit-generic-call-projections.md) later adds explicit scalar type arguments; overload selection remains outside this model. A substitution may be a scalar (`int`, `float64`, `bool`), a Copy runtime value (`string`, `Bytes`, `Json`, `IntVec`, `IntResult`, `BytesResult`), or another in-scope type parameter. No aggregate substitution: fixed arrays and user-defined records are excluded.

The checker validates a generic body against opaque type parameters, not the concrete types of individual callers. A body can copy, return, or forward a parameter where its declared type matches; no implicit promotion, arithmetic, ordering, equality, indexing or projection is granted to an opaque parameter. Normal operations on concrete types inside the same function remain available. Once the checker accepts a definition it must not become valid only for a subset of the permitted call types. Reject a recursive call-graph component if it contains a generic function, including recursion through ordinary helpers. Existing rules still govern entirely non-generic call components. For acyclic cases, bound specialization analysis to 1024 distinct pairs of a generic function and concrete type arguments, and 65,536 processed generic call edges. Start from all ordinary definitions, not only the entry point; expand each distinct concrete generic instance once. A budget violation is a compile-time error rather than a partial build. Neither budget limits runtime invocation counts. Generic records, traits, trait bounds, type arguments on calls, and ownership/effects are undecided by this ADR.

## Concrete result ABI at the source level

Use two distinct opaque, Copy types instead of adding language-wide sum types or exceptions. `IntResult` holds either an `int` or an error code. `BytesResult` holds either `Bytes` or an error code. The source language cannot fabricate a tagged value or mistake a handle for an integer. This does not freeze a Rust memory layout or foreign ABI.

| Result producer | Type | Outcome |
| --- | --- | --- |
| `try_float_to_int(float64)` | `IntResult` | Same numeric domain and truncation as the checked conversion in ADR 0006; invalid input is an error. |
| `try_i64_from_be(Bytes)` | `IntResult` | Exact signed 8-octet big-endian decoding; other lengths are invalid. |
| `try_bytes_from_hex(string)` | `BytesResult` | Even hexadecimal digits, case insensitive, no prefix/whitespace; reject invalid or oversized input. |
| `try_store_read(string)` | `BytesResult` | Bounded read under the existing storage capability; expected access/read failures are returned. |
| `try_tcp_exchange(Bytes)` | `BytesResult` | Bounded exchange with the configured numeric endpoint under the existing TCP capability; expected access/connect/exchange failures are returned. |

For a result family `int` or `bytes`, `<family>_result_ok(r) -> bool` tests success, `<family>_result_code(r) -> int` is zero on success or the corresponding error code, and `<family>_result_or(r, fallback)` yields the contained value or a same-type fallback. The fallback argument is eager. Codes have fixed meanings for these APIs: **0** success, **1** invalid input, **2** denied, **3** not found, **4** I/O failure, **5** limit, **6** timeout. A source may return only the applicable subset. Success never carries an error code. Shared value arenas, execution meters, and other runtime invariants can still trap; the result suite is not a catch-all. The legacy trapping forms retain their contract. No arbitrariness in filesystem paths, remote peers, key operations, or protocol trust is introduced.

## Local package selection

The `package` CLI resolves the entry from a strict local UTF-8 `dur.project`: one `name`, one dotted numeric `version`, and one portable basename `entry` ending in `.dur`. Optional blank lines and whole-line comments do not add fields. There is no dependency or network resolution; metadata selects no compiler version. An entry must be an ordinary local file inside the specified directory, not an absolute/traversal path or link/reparse redirect. Imports are unchanged: flat local linking, checked under the entry's directory. The five subcommands delegate to the corresponding existing checks, diagnostics, native run/build, or Rust export. No publication or security sandbox follows from a valid manifest.

## Conformance and future scope

Check inference from two differing call types, forwarding between generic functions, inconsistent repeated parameters, non-inferable return-only parameters, prohibited aggregate or operator use, and direct/indirect generic recursion. Check success, malformed input, denied permissions, bounded I/O, and fallback accessors without conflating process traps with reported result errors. Verify JSON diagnostic success/failure and package path restriction separately from runtime tests. The release readiness manifest is an independent gate. This ADR does not promise a stable release, a fully featured package system or standard library, a stable C ABI, safe foreign memory, or production auditing.
