# DUR 2.1.5: scalar trait receivers and concrete associated equalities

Partial executable inventory for
[ADR 0085](../adr/0085-statically-inferred-trait-receivers.md),
[ADR 0088](../adr/0088-associated-type-equality-bounds.md), and
[ADR 0093](../adr/0093-borrowed-scalar-trait-receivers.md).
It specifies ordinary native static dispatch only, not a general trait or
lifetime system, a deterministic contract, or a foreign ABI.

### `DUR-RECEIVER-SHAPE`

A static trait receiver can be `Self` by value or a shared or exclusive
first parameter `ref Self` or `mut ref Self`. A concrete implementation
matches that receiver kind and referent exactly. Loan receivers are limited
to int (including int64) and bool. Ordinary checked numeric scalars, char
and bool can be value targets. Other parameters and results follow the existing scalar static
signature rules. A method cannot return a borrowed receiver.

### `DUR-RECEIVER-CHOICE`

Qualified `Trait::auto::method(receiver, ...)` selects using its first
argument's value type or reference referent; it evaluates that expression
once, before trailing arguments. The receiver kind, trailing argument types
and arity must match the selected static method. No automatic loan, dereference,
conversion, result-driven inference, or ambient method search occurs.
An explicit scalar target selects the same checked implementation when
the receiver matches. Defaults and overrides use the same receiver rules.

### `DUR-RECEIVER-LOANS`

The caller must form a valid loan of a named local or an admitted field
place, pass an eligible named loan, or explicitly reborrow. The loan
remains live while later call arguments evaluate. A conflicting overlapping
mutation is rejected, but disjoint fields can be used independently.
Exclusive calls update the caller's place rather than a copied scalar.

### `DUR-RECEIVER-EFFECTS`

A shared receiver can appear in a `pure static` declaration. An exclusive
receiver cannot make that promise because it can change caller-visible
state. Pure callers may not transitively invoke forbidden effects through
inferred or explicit dispatch. Selecting via `auto` does not disguise
the checked method body or its effects.

### `DUR-RECEIVER-ABSTRACT`

A value receiver that is an opaque generic type parameter needs a proof
of the explicit trait (including a valid supertrait implication) and a
`pure static` declaration. Assumed linked implementations cannot replace
a required generic proof. Abstract borrowed receivers such as `ref T`
are not admitted. No runtime vtable is introduced; the bounded conservative
generic recursive-component restriction still applies.

### `DUR-RECEIVER-EQUALITY`

A generic bound can constrain up to eight distinct members of its named
trait to supported ordinary scalar types, e.g. `T: Convert<Input=int, Output=bool>`.
The chosen member must be declared by that trait, not merely inherited
or spelled the same in another trait. Inference still comes from ordinary
formal inputs. A concrete call must have the exact refinement in its
implementation. An abstract forwarded call must have an equal proof in its
own bound, not agreement among the currently linked implementations.

### `DUR-RECEIVER-PROJECTION`

A concrete receiver determines the chosen trait's associated types. In an
abstract qualified value call, each associated member used in the method
signature needs its own concrete equality. Trailing argument and result
types are checked against that exact scalar; incompatible projections are
not coerced. General projection syntax, equality to another type parameter,
blanket impls, borrowed generic returns and dynamic dispatch are not covered.

### `DUR-RECEIVER-SCOPED`

A scoped call uses a public trait's full name from a direct import.
Imported traits and their members retain separate nominal identities; no
implicit alias or transitive re-export is created by a default,
implementation or another import. A default body resolves in its defining
module, while dispatch chooses the checked implementation for the receiver.

Run `python3 tools/release/native_draft215.py --tranche trait-receivers --compiler /path/to/dur-next`.
The tracked cases exercise exact diagnostics with an empty PATH and real
native debug/speed execution through source and package entry points.
They do not authorize a release.
