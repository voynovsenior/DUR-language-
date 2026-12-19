# DUR 2.1.5 specification coverage audit

This is a non-authorizing snapshot against development commit
`78b6e3cc72a019996192ae2c45a0ef6a416a55ec`, tree
`5d27eabe2559808f89d32e5dc79b38703e9860af`. It does not choose a smaller
stable profile, alter the 17 required gates, or count this document as a
review of a release candidate.

## What was observed

- The local-only exact-commit [tracker](DUR-2.1.5-RELEASE-TRACKER.md) reported
  **0 formally verified of 17 required gates**, not zero passing tests.
  Neither tracked stable input named in the
  [stable specification workflow](DUR-2.1.5-STABLE-SPEC.md) exists at that
  commit. There is no full rule-to-fixture matrix to audit or attest there.
- The five 2.1.5 draft case inventories contain **40 rule IDs and 213
  fixtures**: scalar core 9/56, named ownership 10/49, generic enums 7/41,
  scoped modules 8/47, and portable text 6/20. These are counts of tracked
  rules/fixtures, not independent observations of their results or a
  percentage of the full language. The new standard-sums inventory adds
  further executable coverage without filling the stable input filenames.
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
