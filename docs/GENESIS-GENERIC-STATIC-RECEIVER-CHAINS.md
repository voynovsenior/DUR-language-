# Composable generic static receivers

The bounded generic-static IR8 profile can now dispatch through immutable root locals of a declared generic parameter type, and through nested pure static calls whose declared return type is exactly Self. The original source checker validates type, direct trait bounds, and effect/ownership obligations. The concrete specialization independently follows each receiver's named type parameter and validates its direct bound, including nested Self chains. A receiver call's original scalar arguments and source evaluation order remain unchanged; no dynamic dispatch or new IR opcode or ABI.

This profile admits expressions such as `T alias=Step::auto::bump(a); return Eval::auto::calc(Step::auto::bump(alias),y);` with explicit `T:Step+Eval` and an explicit int/Bool specialization. Distinct generic parameter types are separately tracked. Concrete locals, concrete-returning calls as inferred abstract receivers, arbitrary expression receivers, mutable aliases, inherited bounds, and aggregate/projection receivers remain outside this extension. All original static trait bounds and limits remain.

Tests: `cargo test --locked --test genesis_typed_generic_static_chains --test genesis_typed_generic_static_trait` and Linux LLVM x64/VM independent oracle.
