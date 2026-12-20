# DUR 2.1.5 specification coverage audit

This is a non-authorizing snapshot against development commit
`e2032e41fcdfcaae869c583d272f6d530bd67bd4`, tree
`1c69a75def9de627c95c094043060a64e41b86ac`. It does not choose a smaller
stable profile, alter the 17 required gates, or count this document as a
review of a release candidate.

## What was observed

- The local-only exact-commit [tracker](DUR-2.1.5-RELEASE-TRACKER.md) reported
  **0 formally verified of 17 required gates**, not zero passing tests.
  Neither tracked stable input named in the
  [stable specification workflow](DUR-2.1.5-STABLE-SPEC.md) exists at that
  commit. There is no full rule-to-fixture matrix to audit or attest there.
- The commit-pinned draft auditor counted **113 distinct draft rules and
  644 planned fixtures across 13 profiles**. It inventories declarations,
  does not execute them, and establishes no percentage of the full language.
  Separate runners are required to prove actual outcomes and to detect gaps.
- Other independent evidence exists in the tree: the selected 2.1.4
  conformance corpus, Cargo tests, wire/replay vectors, host interoperability
  tests and ZIP workflows. They are not interchangeable with a frozen,
  complete normative matrix and receipts for the exact stable candidate.

## What still prevents a complete claim

| Area | Remaining work; no change to scope |
|---|---|
| Full language and grammar | The [language draft](../specifications/LANGUAGE.md) lists more integer widths, collections, casts, looping constructs, patterns and concurrency than the checked vocabulary. The stated supported semantics and complete required rule inventory are not frozen. Every required rule still needs a definite disposition and executable coverage. |
| Ownership | Source-bound compatible returns, local affine byte records and named nested moves cover bounded use cases. They do not establish generalized lifetimes, general partial moves beyond admitted places and types, or specified deterministic resource destruction. |
| Traits and algebraic types | Bounded scalar methods/bounds and finite nominal generics do not imply general type arguments, receiver lifetime rules or full coherence. Verified Copy sums and same-family propagation do not support arbitrary owned payloads or generalized propagation. |
| Modules and effects | Local visibility and pinned offline dependencies/import edges do not establish separate module compilation or a network registry/resolver. Pure/scalar checking is not a general typed effect and capability contract. |
| IR and ABI | Typed scalar paths (including the bounded float profile) are narrower than ordinary native constructs. General transformation equivalence, ABI layouts for general data, and platform-specific linked calls are not covered by the scalar and integer-record examples. |
| Deterministic execution | Cross-architecture integer/transaction vectors, D3S1/D3T1 and rollback are bounded. A general host/state capability contract and verified exact stable behavior are outstanding. Emulated QEMU boots are not evidence of physical device support. |
| Standard library and tooling | UTF-8/decimal, selected codecs, collections and host APIs do not cover the full library roadmap or its portability. Protocol and migration probes do not replace clean installs and a supported compatibility/migration policy for the whole toolchain. |
| Distribution | All four native stable ZIPs must be built and smoke-tested at the exact candidate and reproduced in independent clean lanes. Development builds are useful evidence for code changes, not for final artifact identity. |
| Limits and performance | Source/VM quotas and scalar verifier accounting bound specific paths. Whole-profile worst-case resource checks, a reviewed fixed-runner regression baseline and incremental evidence remain outstanding. |
| Independent review and reference projects | A review of the exact candidate, disposition of critical findings and the protected release acceptance are separate. Bounded replay, warehouse and emulator examples do not establish the full reference project matrix or production blockchain and phone OS behavior. |

Do not merge the partial inventories blindly into the stable filenames.
First reconcile the required semantics (including unsupported draft items)
without silently changing the promised scope, connect each rule to accepted
and rejected programs or exact runtime observations, then run the
candidate-specific evidence pipeline and independent review.

## Source requirements crosswalk

The following index covers the original four specification files and every
ROADMAP item. Paths identify executable checks to inspect or run. A path
beside a group establishes no claim for rules outside its fixtures. In
particular, spec_matrix.py requires the historical 1.4.1-dev compiler.
For current draft inventories use tools/release/native_draft215.py and
the named ownership, module interface and DUR3 source runners in that
directory. Each case file under docs/specification names its rule and
expected operation. Cargo integration tests below live in tests/.

| LANGUAGE.md and GRAMMAR.ebnf requirements | Executable checks | Outstanding scope |
|---|---|---|
| UTF-8 including comments, ASCII case-sensitive identifiers, whitespace, comments/doc comments, longest match, bases/separators, quotes/escapes, Unicode scalars, reserved words | scalar-core cases (LEXICAL, DECIMAL), text_scalars.rs, protocol215.py | Numeric bases and separators, full escape/char, documentation and keyword vocabulary need an agreed grammar and exhaustive acceptance/rejection. |
| Scalar widths and aliases, IEEE floats, strings, bool, void/never, containers, null exclusion, contextual ranges, conversions, checked arithmetic/division/shifts and wrapping | signed_min215.rs, deterministic.rs, fixed_arrays215.rs, generic_option_result214.rs, scalar-core TYPE/ARITHMETIC | Whole width/alias/operator matrix, cast failure, wrapping library, all containers and representations. |
| Declaration/path/module/import, modifiers, initialized bindings, mutability, const, auto, scope, same-scope duplicates, privacy | scoped_modules.rs, scoped_types.rs, static214.rs, scalar-core BINDING and scoped-modules cases | Complete modifier combinations, constant evaluation, lexical scope and export/import interaction across all declaration types. |
| Expression grammar from primary through postfix, unary, product, additive, shift, comparison, equality, bitwise and logical operators, precedence/associativity, left-to-right order, short circuit, assignment statements, no increment/decrement, bounded indexing/get, boolean conditions | scalar-core ORDER/CONTROL/LEXICAL, algebraic_control214.rs, fixed_arrays215.rs | Evaluation order and checked access for every expression form, bitwise/shift precedence, all assignment operators, full get semantics. |
| Statements and blocks, if/else, while, exclusive-range for, loop, break/continue, exhaustive match without fallthrough, reachable returns | scalar-core CONTROL, enums214.rs, algebraic_control214.rs, frontend.rs | All loop/exit combinations, pattern domains and definite returns in the full grammar. |
| Functions/modifiers, parameters, generic bounds and type application, record declarations/literals with each field exactly once, tagged typed variants, explicit trait impl/coherence, no inheritance | generic_records215.rs, generic_enums215.rs, supertraits215.rs, associated_equality215.rs and trait-receivers cases | General instantiation, trait coherence/lifetimes and full declaration grammar including constructs omitted by the draft EBNF. |
| Explicit moves, Copy restriction, shared/exclusive references, drop exactly once on normal exit, Option/Result, matching-family propagation, no implicit conversion or unwind | ownership214.rs, projected_record_lifetimes215.rs, affine_sums215.rs, propagation214.rs | Full place/region analysis and destruction traces on all exits, complete payload and propagation coverage. |
| Async/await, structured tasks, Send/Sync constraints, restricted mutable globals, transitive pure/deterministic effects, host-issued capabilities | pure_static215.rs, transitive_pure215.rs, deterministic.rs | Structured concurrency, sound thread sharing and general capability typing. |
| Secure default forbids raw pointers/unsafe FFI; deterministic forbids float, nondeterministic sources, ambient I/O, unordered iteration and meters execution; isolated system FFI | deterministic.rs, dur2_profile.rs, c_abi.rs, dur3_transaction.rs | All effects/host boundaries and profile transitions, deterministic cost/ordering for all operations. |
| Standard module list (core through encoding), capability-gated I/O, separate duros.* and durchain.* | stdlib_portability214.rs, decimal_text215.rs, portable-text cases, tools/workspace/test_workspace.py | Per-module APIs, portability, host authorization and both platform packages. |

| COMPILER.md, SECURITY-MODEL.md and ROADMAP requirements | Executable checks | Outstanding scope |
|---|---|---|
| Freeze grammar/semantics and resolve drafts by ADR; modular Rust lexer/parser/AST/diagnostics; resolution and static types | frontend.rs, check_json.rs, scalar-core and scoped-modules cases; stable_spec215.py checks candidate inputs | Full stable text/fixtures, diagnostics and modular implementation across the full language. |
| Formal ownership and borrow checker; initialization/ownership at joins, no invalid access/races, lexical loans, escape and partial-move rules, reverse-order drop and abort on trap | ownership141.rs, partial_owned_fields215.rs, reborrow214.rs, bytecode_flow.rs | Full type/lifetime soundness, destruction/abort and concurrency semantics. |
| Capability/effect checker, explicit allowlist, nonforgeable/nonserializable host-issued handles, OS enforcement, no unsafe in owned safe Rust, isolated FFI, no unchecked indexing/pointer arithmetic | transitive_pure215.rs, deterministic.rs, c_abi.rs, profiles214.rs | End-to-end host sandbox and all capability/FFI boundaries; selected rejection and bounds tests cannot prove memory safety. |
| Typed HIR/MIR, verifier, optimizer and native ABI; proposed ARM64/x86-64 LLVM and later WASM; runtime/CLI integration | verified_records215.rs, shared_scalar_ir215.rs, c_abi.rs, freestanding214.rs, tools/workspace/test_provider_objects.py | All stages/types/transforms, target ABIs and backends; backend proposals require explicit disposition. |
| Versioned canonical deterministic bytecode/DVM, typed stack/control flow, checked operations, memory/call depth/fuel limits, reject unknown opcodes/lengths before execution, no JIT, transactional commit/rollback, no ambient calls; specify wire, gas, ABI, consensus semantics | bytecode_flow.rs, dur2_profile.rs, dur3_transaction.rs, tools/release/{consensus214,wire_compat214}.py | Independent consensus validation, full state/host interface and metering envelope. |
| Standard library and package tooling; CLI compatibility and install/migration | stdlib_portability214.rs, tools/workspace/test_workspace.py, tools/release/{protocol215,wire_migration215}.py | Full library coverage, compatibility policy and clean installs on all supported hosts. |
| Bound input, parser nesting, allocations and VM fuel; fuzz lexer/parser/verifier, differential tests and independent audit against malformed input, supply chain, miscompilation, exhaustion and hostile hosts; formalize soundness/consensus; no custom crypto | frontend.rs, scalar_verifier_budget215.rs, tools/release/{limits214,generated214}.py, tools/perf/release_compare215.py | Whole-profile worst cases, systematic fuzzing, independent review, formalization, supply-chain and cryptographic implementation review. |
| Separate DURchain implementation on validated DUR, permissioned BFT with separate execution/consensus; DUROS hardened Linux, independent signed updates, isolated Android VM and offline boot | ledger214.rs, dur3_transaction.rs, examples/{qemu_boot214,qemu_arm64_boot214}/ and QEMU workflow | Full network/consensus and OS integrations, signed update and isolation validation, representative hardware/offline boot. |

Release-only obligations also remain. For all 17 exact gate IDs and their
individual outstanding conditions see docs/stability-gates-2.1.5.json.
The host/repro workflows, performance comparisons and release preflight
are executable entry points; only the candidate-specific receipts and
independent review can attest the corresponding release criteria.

### Imported source and package UTF-8

The scalar lexical inventory rejects one malformed entry-file comment.
The packaged CLI protocol check now exercises decoding after a CRLF and
multibyte prefix in an imported source. It checks a valid final scalar
and five distinct invalid sequences: isolated continuation, overlong
encoding, surrogate, above U+10FFFF and a truncated scalar at EOF.
Both commands must locate the first invalid byte in the imported file
and report a load error. With valid sources and a malformed manifest,
direct source checking succeeds and package checking reports a project
error at the manifest byte. These observations concern 2.1.5 development
binaries. Diagnostic wording remains outside the public JSON schema.

From the repository root, build and run with:

```sh
export CARGO_TARGET_DIR="$PWD/target"
cargo build --locked -j2 --bin dur-next --bin dur
python3 tools/release/protocol215.py --compiler "$CARGO_TARGET_DIR/debug/dur-next" --vm "$CARGO_TARGET_DIR/debug/dur" --suite 2.1.5-dev
```

### Scalar arithmetic differential checks

`tools/release/scalar_oracle215.py` deterministically generates positive signed
64-bit arithmetic, bitwise and shift observations. The same observations are
executed by the verified ordinary native path, the ordinary checked-AST
fallback, and the verified deterministic source profile. The runner inspects
emitted functions to require the intended code paths, then compares results
against separate Python integer arithmetic. On GNU/Linux x86-64,
`--direct` also compares a fourth path: the executable built by lowering
verified control flow directly to assembly and linking it with the system
assembler/linker. The exact seed and first divergent
operation/operands identify a failing case. Named scalar-core fixtures and
Cargo tests remain responsible for invalid expressions and trap ordering.
This is development evidence, not an assurance of full-profile equivalence.

### Checked integer casts

The independent range model in tools/release/integer_cast_matrix215.py
uses boundary values for every ordered pair of the eleven ordinary
integer widths, including uint256. It compares both exact native values
and typed OutOfRange results in 603 observations. This does not cover
floating point conversion, verify the deterministic profile, or make
the draft stable.

### Formatter round-trips

The development runner tools/release/draft_format_roundtrip215.py checks
accepted ordinary source and package fixtures from an exact tracked
commit. With Rust and Cargo absent from PATH it compares the file and stdin
formatter outputs, stresses first-line indentation, checks the result is
a fixed point and then asks the compiler to check the formatted program.
For type and ownership rejections it verifies the diagnostic code and
message and preserves the selected single-line source bytes. The local
editor bridge discovers the versioned format_stdin interface before
advertising formatting, retaining diagnostics for older compilers.
It does not build or execute the programs, establish a stable editing
contract or certify complete grammar coverage.
