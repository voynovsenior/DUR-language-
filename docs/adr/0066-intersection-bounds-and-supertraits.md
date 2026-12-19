# ADR 0066: conjunction bounds and explicit supertrait coherence

DUR Next ordinary generic functions accept `T: A + B`: the inferred
argument must satisfy **every** listed trait. With a concrete argument this
means a valid, explicit implementation on the exact resolved target type;
an abstract argument must carry the obligation itself or an obligation
that implies it by the supertrait relation. Equality and arithmetic are not
granted by a bound. Marker-only and method-bearing traits both participate.

```dur
trait Visible {}
trait Audited {}
trait LedgerEntry: Visible + Audited {}
impl LedgerEntry for int {}
impl Visible for int64 {}
impl Audited for int {}
T inspect<T: Visible + Audited>(T x) { return x; }
T read<T: LedgerEntry>(T x) { return inspect(x); }
int main() { return read(42); }
```

A trait can list up to eight distinct direct supertraits with `:` and `+`.
Each function type parameter can list up to eight distinct direct bounds.
Order does not affect validity. A trait cannot have an unknown or duplicate
direct supertrait, a cycle, more than sixteen edges on its longest
ancestor chain, or more than 64 distinct ancestors. Each concrete impl
must have separately declared impls for its direct parents on exactly the
same target, regardless of textual order; recursively checking those impls
enforces all ancestors. Neither inheritance nor redundant obligations
create another implementation. Existing whole-project uniqueness applies
to the resolved trait/target pair, including `int` and `int64` aliases.

The scoped loader applies the existing direct-import/visibility rules to
each bound and supertrait. A public trait cannot expose a private
supertrait. Distinct trait declarations with the same short name retain
distinct identities. The native backend preserves the graph with Rust
supertrait declarations and preserves the conjunction on generic
functions. The separate deterministic scalar profile is unchanged.

Supertraits express implementation prerequisites and type-obligation
implication only. They do not inherit method names or associated-type names
into the child interface. Declare/call those members explicitly on the
trait that owns them. This slice does not add blanket impls, specialization,
trait objects, generic method projection, or orphan-policy changes.
