# DUR 2.1.5: shared projected record return provenance

Partial executable inventory for
[ADR 0102](../adr/0102-shared-record-projection-lifetimes.md) and
the concrete generic record extension in [ADR 0112](../adr/0112-concrete-generic-record-projection-loans.md).
The local alias and whole-record result cases also exercise
[ADR 0117](../adr/0117-local-named-record-reference-aliases.md) and
[ADR 0122](../adr/0122-whole-record-source-bound-returns.md).
It specifies shared scalar loans returned from named shared record
parameters in the ordinary native profile. It does not specify exclusive
projected return rules, arbitrary region inference, abstract generic
borrowed types or external ownership/ABI conventions.

### `DUR-PROVENANCE-DOMAIN`

An ordinary function can take a shared `ref Record` parameter when
the named record or concrete generic record contains only int/int64, uint/uint64, bool, char or float64 leaves,
possibly nested. The parameter permits read-only field access. A caller
may lend a named whole record binding or forward a matching shared record
parameter. It does not store a record reference in an aggregate or infer
it as a generic type. Whole-record reference results require the specific
origin contract below.

### `DUR-PROVENANCE-INSTANCES`

A borrowed concrete generic record resolves by its declaring module and
exact normalized type arguments. For example, `ref Slot<int64,bool>`
and `ref Slot<int,bool>` refer to the same instance, but
`ref Slot<bool,int>` and the same spelling from another module do not.
Eligibility uses all transitive leaves of that concrete layout, including
fields unrelated to the chosen result. A bare template is not a record
type, and argument inference of a borrowed template is not supported.
A non-generic record can also project into a concrete generic record
field when its own layout is eligible.

### `DUR-PROVENANCE-ALIASES`

A named local can immutably bind an initialized shared or exclusive loan
of an eligible record. Initializers can borrow a named owner or reborrow
an existing reference of matching nominal type. Binding an existing
exclusive reference by name reborrows it; the parent can be reused after
the child's last use. The alias does not create a new provenance root,
and an exclusive ancestor's whole-record guard is not bypassed by making
a shared alias. A scalar result that outlives the alias still inherits the
original loan. Bindings cannot be reassigned, shared loans cannot be
upgraded, and local owners cannot escape through a borrowed scalar result.

### `DUR-PROVENANCE-WHOLE`

A whole-record reference result requires `from parameter` with no
projection. The parameter must be a borrowed reference to the same exact
nominal record, including its materialized arguments and declaring module.
Shared results can originate from shared or exclusive inputs, but they
must be returned as shared loans. An exclusive result requires an
exclusive input. Every return, including a relay through aliases and
calls, must preserve the matching input root. The whole guard continues
through callers and their derived field loans until last use, without
holding unrelated arguments after the call. A call or trap in the
original return expression is evaluated once even when the returned
reference's identity is known statically.

### `DUR-PROVENANCE-PATH`

A shared `ref int` or `ref bool` result can declare
`from parameter.child.field`. The origin begins at a matching borrowed
record parameter and names an exact declaration-resolved path of at most
eight components after its root. The named leaf must match the declared
result's scalar type; a record-valued path alone is not a scalar origin.

### `DUR-PROVENANCE-ORIGIN`

Every return must derive from the declared parameter and exact field
path, directly or through functions whose own checked origin preserves
that path. Identical leaf types do not make a sibling eligible; another
input does not acquire the origin merely by having the same type.
The rule applies to each checked return path, not only one chosen at run time.

### `DUR-PROVENANCE-ESCAPE`

A local record or a shadow that happens to have the origin parameter's
spelling cannot supply a returned field loan. Relaying that local field
through another checked function does not extend its lifetime. Uses
within the operation and before leaving the owner scope can still be valid.

### `DUR-PROVENANCE-FOOTPRINT`

Exact provenance is narrower than the caller conflict footprint. A
live result of a call borrowing the whole record retains that whole
shared caller loan until the result's last use, including a result
forwarded again through an origin-preserving scalar relay. Mutation or
exclusive borrowing of any overlapping part, even a disjoint sibling of
the returned leaf, must wait. A direct loan of a field initiated by the
caller uses its existing field-only footprint rather than the whole-call
footprint.

### `DUR-PROVENANCE-INDEPENDENT`

A different borrowed argument is not retained by a returned field loan
merely because it was passed to the same function. After the call it can
be used independently if disjoint from the origin. During evaluation of
the full call, existing loans still participate in ordinary overlap checks;
a later exclusive argument cannot overlap the first whole-record loan.

### `DUR-PROVENANCE-EVALUATION`

Native lowering first evaluates the original checked return expression
once; it does not skip calls, effects, or arithmetic traps in that
expression. It projects the same checked origin from the preserved
input reference, without extending an unrelated reborrow. The language
type checker and ownership checks still apply to all source in that path.

### `DUR-PROVENANCE-SCOPED`

A public scoped function can expose an eligible public record parameter
and scalar origin. The scoped caller imports its defining module and
uses a matching record place. A public function cannot expose its
module's private record through a borrowed parameter merely because
the returned scalar itself is public.

Run `python3 tools/release/native_draft215.py --tranche projected-loans --compiler /path/to/dur-next`.
The tracked cases exercise exact, toolchain-free diagnostics and real
native debug/speed execution through both source and package entries.
They are not stable attestation or an extension of deterministic, VM,
freestanding, native-provider or external ABI profiles.
