# Genesis bounded scalar lexical blocks (experimental)

The legacy DUR checker already supports lexical scopes. Typed Genesis IR8 now admits a bounded subset of ordinary explicit scoped scalar source blocks:

```dur
int f(int x) {
    mut int total = 0;
    {
        int x = x + 1; // initializer resolves the outer parameter
        total = x;     // assigns the outer mutable binding
    }
    {
        mut int x = 20;
        {
            int x = x + 1;
            total += x;
        }
    }
    return total + x; // outer parameter restored
}
int main() { return f(10); }
```

The original full lexical/type checker runs on a separate AST before rewriting. Then source block locals receive deterministic collision-free private scalar names; all variable reads and assignment targets resolve against the correct lexical scope. Initializers evaluate before adding the new binding. Eager source evaluation order, including traps in unused scoped declarations, is preserved. Mutations use existing scalar versioned-slot lowering. A block can be an ordinary linear prefix or the final root/block terminal tree; final if branches must themselves be single ordinary terminals. No branch-local lexical blocks, arbitrary early return from prefix blocks, nested loops/joins inside scope blocks, inferred types, reference or ownership/lifetime lowering, RAII/destruction or sum/aggregate scoped payloads. Scope locals are flattened to scalar slots; physical lifetime minimization is not claimed, and resource admission remains conservative for those slots.

Limits per affected non-generic scalar-signature function: depth 4, up to 8 plain blocks, 64 explicit int/Bool local declarations and 128 counted statements (including nested blocks/terminal branches). Same-scope duplicates, shadow leaks and immutable assignment errors remain rejected. Existing plain root scalar code, prior parser-generated range/match profiles, ordinary DUR parser and IR8 wire are unchanged. Recovered code represents unique names/slots rather than original lexical spellings.
