# Genesis guard-proved finite dynamic range (experimental)

Existing literal signed ranges unroll up to 32 iterations. The typed IR8 profile additionally admits one finite dynamic range source site per module when an explicit, source-written guard proves the exact bound:

```dur
int total(int n) {
    if (n >= 0 && n <= 7) {
        mut int result = 0;
        for (int i in 0..n) { result += i; }
        return result;
    } else {
        return -1;
    }
}
int main() { return total(4); }
```

Exactly one root terminal `if` in a non-generic scalar-signature function, canonical `n>=0 && n<=K` guard on an immutable signed i64 parameter, literal `K` in 1..7, one root `for(int i in 0..n)` in the true scope. The true sequence permits explicit scalar local bindings/linear assignments and requires one terminal return. No parameter shadowing in that prefix. The false branch is one source-written scalar return. There is no implicit clamp or invented trap for invalid bounds: the original guard decides and out-of-range values execute the user's own fallback. Before transforming, the ordinary checker validates the actual guarded dynamic source, types, ownership and assignments.

The compiler produces `K+1` deterministic internal scalar helper functions, each with a literal range count 0..K and otherwise the exact original true-scope sequence. Guard true selects exactly one helper using signed equality comparisons; the last else is K because the guard proves it. Guard false executes the original false return. Existing literal-range pass validates and unrolls each helper, including pre-range initialization, per-iteration assignment order, checked arithmetic and conservative zero-range restrictions (calls in a potentially erased zero-count body are refused). Source-selected checked traps and lazy execution are preserved. Generated comparisons/calls have normal actual IR8 fuel costs; no equivalence of fuel to a native while loop is claimed. Existing module resource limits (including total 8 literal range sites after specialization, 128 functions, IR/expansion limits) still apply and may refuse larger mixtures.

No arbitrary runtime loops, dynamic starting bound, general dynamic upper expression, unbounded iteration, nested/conditional loop body, break/continue, reference/ownership lowering or new IR opcode/trap type. Existing static range and legacy wire behavior unchanged. Recovered code is the equivalent finite helper/guard form, not original loop syntax.
