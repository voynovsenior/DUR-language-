# ADR 0017: opt-in deterministic scalar check

The draft calls for transitive effects, and excludes floating point, time,
randomness, networking, unordered iteration and ambient I/O from the
deterministic profile. This increment implements a conservative executable
check for the existing concrete `int`/ `bool` subset. It does not change
ordinary `check`, `build`, `run` or the supported C ABI.

```sh
cargo build --locked --bin dur-next
target/debug/dur-next check-deterministic project/main.dur
```

The check loads the ordinary validated local project (including its imports),
runs the existing front end, then walks all linked declarations and bodies.
Concrete scalar bindings, checked integer arithmetic, Boolean operations,
branches, loops and calls to other validated project functions are allowed.
The scanner checks syntactically unreachable code and unused helpers as
well as the entry point; no function can introduce a host/runtime call
transitively. Any disallowed type or unsupported AST construct fails
closed. Floats, aggregates, type parameters, traits, loans and runtime
handles or built-ins are outside this first profile.

The command does not compile or execute generated code and invokes no host
Rust toolchain. A passing check is an assertion about this source snapshot
and this syntactic subset, not a proof of termination, trap freedom, resource
availability, isolation, bit-identical native builds, workload meter (gas)
equivalence or consensus suitability. No execution profile or runtime switch
is implicitly attached to a later ordinary build.
