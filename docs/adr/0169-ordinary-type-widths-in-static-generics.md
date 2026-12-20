# ADR 0169: checked scalars in ordinary static generics

Ordinary static value traits, associated-type bindings, generic calls and
demand-instantiated nominal types admit the same closed set of checked
numeric scalars (including float32 and uint256), booleans and characters.
Aliases canonicalize before trait coherence, type projections and nominal
instance selection. Existing bounds on monomorphization and symbolic call
edges stay in place. Borrowed trait receivers remain restricted to int and
bool; deterministic execution and foreign ABI admission do not change.
