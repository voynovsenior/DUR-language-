# Genesis direct local scalar loans (experimental)

The legacy DUR checker already implements an ownership-only control-flow graph for references. The typed Genesis IR8 profile now admits a bounded direct local subset of that existing reference semantics, without adding a reference/pointer ABI:

```dur
int main() {
    mut int value = 20;
    mut ref int loan = mut ref value;
    *loan = *loan + 22;
    return value; // allowed after loan's final use by original checker
}
```

Shared `ref int/bool` and exclusive `mut ref int/bool` local aliases require an explicit initializer directly borrowing an already initialized scalar root or immutable scalar parameter. Exclusive loans require a mutable scalar owner. Prefix declarations and assignments are linear at the function root, then an ordinary scalar return/terminal-if tree. At most 16 loans/function, 32/module. Scalar function signatures only. Original full type and CFG ownership analysis (`check_program`, including loan conflicts and lifetime/last-use checks) runs on the original loan-bearing AST before substitution. Overlapping incompatible loans, owner access while a conflicting loan is live, writes through shared refs, type mismatch and escape are still errors; original diagnostic codes/messages and paired checker byte ranges retained when available (`<source>` denotes the provided unlinked source).

Each admitted loan resolves to a single distinct original scalar binding; duplicate/shadowed roots are rejected. The compiler erases only the explicit reference declarations after checking, rewrites dereference reads to the exact scalar owner, and rewrites exclusive dereference assignment to an ordinary assignment to that owner. RHS evaluation order and checked traps remain; existing scalar mutation lowering versions the owner into immutable IR8 slots. Sequential loans after last use, multiple compatible shared loans, and simultaneous exclusive loans of distinct owners follow original ownership rules. Erased references have no runtime representation: not pointer arithmetic, borrowing across ABI/FFI, heap allocation, general borrow checker upgrade, native lifetime layout, RAII/destruction, reference-producing call, reference rebinding/exclusive reborrowing, aggregate projections, nested reference scopes, escaping references or general lifetime polymorphism. Ordinary DUR parser and IR8 wire are unchanged. Recovered code shows scalar owner operations rather than recreating source loan identities.

The Phase74 extension separately admits a bounded explicit *shared* reborrow chain; see `GENESIS-LOCAL-SHARED-REBORROWS.md` (no change to direct exclusive-loan profile).
