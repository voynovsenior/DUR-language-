# ADR 0076: pure static trait contracts and dormant default call shapes

The static scalar trait subset accepts `pure static` on a trait declaration
(the declaration can end in a semicolon or supply a default body).
The contract applies to every implementation of that chosen method, whether
it inherits a default or provides an ordinary `static` override. The
implementation does not repeat the modifier. The resolved implementation
must satisfy the same transitive external-effect check as an ordinary
`pure` function, even if never reachable from the entry point. Inherited
defaults calling a method through `Trait::Self::method` follow the selected
implementation, not a bypass around its effects. Unmarked methods and
effects remain governed by their existing rules.

```dur
trait Count {
    pure static int total(Self x) { return Count::Self::one(x) + 1; }
    pure static int one(Self x);
}
impl Count for int {
    static int one(int x) { return x; }
}
int main() { return Count::int::total(41); }
```

Even a dormant default (no inheriting implementation) must refer to declared
static members with the exact argument count, including calls inside dead
branches and to forward declarations. Names refer to the declaring trait,
not to its supertraits. A dormant pure default cannot directly call a
known external-effect intrinsic or directly call a declared static method with
an exclusive receiver. The latter is a signature-level effect under ADR 0058,
even for a read-only implementation. The checker still does not fabricate a
scalar instantiation: argument and result types, existence of a concrete
implementation, and indirect effects are checked for each inherited body,
not for every hypothetical type/override.

This extension does not alter associated-type substitution, visibility,
supertrait coherence, or the deterministic scalar profile. It does not add
trait objects, permission handles, or a full effect-polymorphic interface.
