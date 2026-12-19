# ADR 0075: bounded Copy wrapper payloads in native aggregates

Status: bounded extension of ADRs 0047 and 0053, not a stable-profile claim.

In an ordinary or concrete generic record field or enum payload, a native
`Option<X>` or `Result<X,Y>` value is admitted if each leaf is a builtin Copy
scalar or Copy runtime handle. Template declarations also admit bare declared
parameters at any leaf, and count those leaves toward the every-parameter-used
rule. For example, `enum Reply<T> { Empty, Value(Result<Bytes, Option<T>>) }`
contains a Copy byte snapshot, not an affine owner or a loan. The parser
continues to require explicit `int` (alias `int64`), `bool` or `float64`
type arguments for record and enum instantiations. No widening of the eager
instance domain or of nominal identity is necessary.

Wrappers nest at most 16 deep. A Copy atom costs one layout cell, Option costs
one plus its payload, and Result costs one plus its largest alternative.
Each enum variant costs the sum of its positional payloads; the enum costs one
plus its largest variant. The total enum layout is limited to 256 cells and
uses its full width in the existing 512-cell function frame limit. Record
fields contribute their full width to the existing record limits. These are
logical compilation limits, not Rust or C byte layouts.

A wrapper inside an aggregate does not admit a nominal leaf, an array leaf,
an explicit owner, or a reference. This prevents recursive nominal layout
through a wrapper and avoids copying or extending any owned or borrowed
place. The existing ability to put a completed Copy enum into a standalone
Option or Result is unchanged. The native backend uses checked Rust Copy
values; deterministic, freestanding, portable VM and ABI subsets are unchanged.
