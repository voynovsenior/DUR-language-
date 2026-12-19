# DUR 2.1.5: standard sum types and postfix propagation

Partial specification of the supported native behavior in
[ADR 0019](../adr/0019-standard-option-result.md),
[ADR 0022](../adr/0022-parametric-standard-sum-types.md),
[ADR 0024](../adr/0024-standard-postfix-propagation.md),
[ADR 0075](../adr/0075-copy-wrapper-aggregate-payloads.md),
[ADR 0081](../adr/0081-affine-option-result-owners.md),
[ADR 0087](../adr/0087-nested-affine-byte-sums.md) and
[ADR 0097](../adr/0097-nominal-record-payloads-in-standard-sums.md).
It does not freeze C ABI, wire layout, general generics or exception handling.

### `DUR-SUM-CONSTRUCTOR`

`Option<T>` has a unit `None` and a single-payload `Some(T)`.
`Result<T,E>` has `Ok(T)` and `Err(E)`, each with one payload.
A constructor gives its exact type arguments, tag and arity; `None`
does not supply a default type argument. Distinct instantiated types do
not convert implicitly. The payload is evaluated once.

### `DUR-SUM-PAYLOAD`

A standalone Copy wrapper supports a builtin Copy scalar or runtime handle,
a completed Copy enum or record, a legal nested wrapper or an in-scope
generic parameter. Loan and array leaves do not qualify. An owned byte
leaf or affine record leaf makes the wrapper affine, not Copy.
Copy wrappers in bounded record fields and enum payloads can nest around Copy
atoms or a template's declared type parameters, but do not admit nominal
leaves, arrays, owners or references.
Copying a wrapper preserves its tag and its payload; copying a Bytes
snapshot does not create an affine owner or extend a borrow.

### `DUR-SUM-AFFINE`

`Option` and `Result` may nest over builtin Copy atoms, Copy enums,
nominal records and direct `own Bytes` leaves. At least one owned leaf
or affine record makes the static type affine, even when the current tag
does not contain that leaf. Named affine wrappers
are consumed with `move` in argument, return, assignment, match and
propagation expressions. An affine match binding is a fresh initialized
place. Local record fields may contain affine wrappers over the closed
builtin family; such fields are consumed and restored explicitly, making
the entire record affine. Wrappers with nominal leaves are standalone
only, not record fields. Affine wrappers cannot be borrowed, inferred as
generic arguments, or embedded into user enum payloads. The positive fixtures check admission;
the [ownership tranche](DUR-2.1.5-named-ownership.md) executes hosted
transfers and early propagation without replacing the native Copy fixtures.


### `DUR-SUM-LIMITS`

Wrapper nesting is limited to sixteen levels. Option costs one logical
tag cell plus the payload width; Result costs one plus the maximum of its
two widths. A nominal leaf contributes the complete layout width of its
enum or record. The 512-cell function frame cap counts these complete
values. These
are admission limits, not native sizes or foreign layout guarantees.

### `DUR-SUM-MATCH`

Patterns use `Option` or `Result` without type arguments. The
scrutinee is evaluated once and supplies the fully instantiated type.
Every tag must appear exactly once, with its exact arity, and the bound
payload is immutable and local to its arm. An unknown tag, a tag of
another family, or a duplicate or missing arm is an error.

### `DUR-SUM-INFERENCE`

Generic function type parameters may occur recursively in supported
Option/Result formal inputs, results, locals and constructor arguments.
Call inference descends corresponding Option/Result branches and requires
all occurrences of a parameter to agree. Each parameter must be inferable
from a formal input, not a result or a destination context. A generic
leaf cannot stand for an entire wrapper or a nominal value. Caller type
parameters remain distinct even if their spelling is reused by the callee.

### `DUR-SUM-PROPAGATE`

`x?` evaluates its operand once. On `Some` or `Ok` it yields
the payload; on `None` or `Err(e)` it returns from the enclosing
function with that absence or the same error payload. The enclosing
return type must be of the same family; Result's error type must agree
exactly. Success types may differ. Other families, user enums and
dedicated runtime IntResult/BytesResult are not interchangeable.

### `DUR-SUM-ORDER`

Postfix propagation binds more tightly than unary or binary operators
and repeated `?` operators apply left to right. Evaluation already
performed before an early result is preserved; later operands, arguments
and statements are not evaluated. Ordinary boolean short circuit can in
turn prevent evaluation of a `?` expression. Propagation does not
make a success path return or catch runtime traps.

Run `python3 tools/release/native_draft215.py --tranche standard-sums --compiler /path/to/dur-next`.
The development tranche runs exact check-json cases with an empty PATH
and builds real source/package CLI fixtures without a hosted wrapper in
debug and speed. It is not the frozen all-language case inventory.
