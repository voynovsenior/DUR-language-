# ADR 0248 — bounded one-type-parameter i64 specialization

Status experimental. Begin actual generic syntax support in the checked
scalar Genesis interchange profile, not full generics or a second type
system. The ordinary existing DUR frontend must accept the original template
program before any substitution. Reuse its type checking, generic inference,
ownership/cycle and instance bounds. A template has exactly one unbounded
type parameter directly present in at least one formal input. Its parameters,
return, and immutable root local bindings are direct type parameter or
signed int. No trait bounds, associated types, records, enums, generic
containers, borrowing, recursion, mutable state, arbitrary control flow or
general Boolean value support is introduced.

Substitute the sole type parameter with signed int in the qualified
declarations, rewrite only explicit calls with the admitted single int type
argument, then recheck the *entire* concrete AST through unchanged
deterministic checking and existing Genesis lowering/validation. Inferred calls
must type-check as signed int in that concrete program. Inspect all declarations
and dead branches: no hidden rejected template or call is eliminated.

One concrete function per original admitted name, no runtime type parameters,
no additional wire header or opcode. Scope is equivalent to the admitted i64
specialization, not generic behavior for other types. Existing plain-program
bytes remain identical. Recovery emits the concrete editable i64 function,
not the original generic template or source annotations.

Example:

```dur
T keep<T>(T value) { T copy = value; return copy; }
int main() { return keep::<int>(42); }
```

VM returns 42; canonical IR2. The historical deterministic CLI still rejects
generic source, as before. Complete generics/traits and multi-instantiation
monomorphization remain future work.
