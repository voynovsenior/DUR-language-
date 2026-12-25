# Terminal branch-local scalar loans (experimental)
A bounded final root if/else may contain explicit direct local Bool/i64
loans or shared reborrows within terminal arms. Both arms are checked by the
original type and CFG ownership checker, including unselected conflicting
accesses. This precedes reference erasure and helper generation.

    int f(int n, bool choose) {
        mut int x = n;
        if (choose) {
            mut ref int p = mut ref x;
            *p = *p + 22;
            return *p;
        } else {
            ref int q = ref x;
            return 1 / (*q - 20);
        }
    }

The condition is evaluated once. A selected arm becomes one ordinary IR8
scalar continuation helper; the other is never called. Captures contain up
to 16 initialized scalar roots, copied into private locals for mutable
owners; these copies cannot trap and no reference crosses the ABI.
Captures are sorted by name and helper names are collision-checked across
the program. Original arithmetic order and first trap are preserved.
The helper has ordinary call/fuel costs, not a zero-cost native reference ABI.

At most four terminal loan branches per module (eight generated helpers),
128 total functions, 32 direct statements per arm, and previous loan/scope
limits apply. A loan introduced in a nested terminal conditional or in a
nonterminal branch join remains unsupported; no shadowing of visible names,
escaping references, exclusive reborrows, heap or general pointer ABI.
Existing admitted terminal trees without new arm-local loans keep wire.
Tests run source, canonical IR and recovered scalar program, native C/Rust
exports and trace selected helper entries; these finite checks are not a
general proof of ownership correctness.
