# Genesis generic static trait dispatch

This bounded extension combines the previously separate IR8 generic scalar specialization and static trait lowering. Explicit generic type choices are still only int/Bool, with one or two direct generic input types. Pure static methods may be selected using `Trait::auto::method(a,...)` within a generic function, where `a` is an original named generic input parameter, not a local alias or expression. Multiple direct static bounds such as `T:A+B` are checked by the original frontend, then each concrete choice and direct receiver bound are checked again before rewriting to the existing concrete static method.

No dynamic runtime dispatch is introduced. Existing trait limits (four independent names, one or two pure value methods each) remain. Static traits are not combined with empty marker traits in this profile. No aggregate receiver, associated projection, borrowed receiver, inheritance, nonterminal mutation, inferred generic argument, or implicit receiver outside a generic template is added. Every concrete static method is still required to be selected by the admitted program. Generic specializations and checked operations retain original source locations; no IR wire or ABI change.

Prior marker-only generics and explicit static trait programs remain byte-compatible. General generics, dynamic dispatch, closures and shared concurrency are still separate tasks.

Tests: `cargo test --locked --test genesis_typed_generic_static_trait --test genesis_typed_generic --test genesis_typed_trait --test genesis_typed_multi_trait --test genesis_typed_trait_defaults` and Linux x64 native independent VM/LLVM arithmetic oracle `python3 tools/genesis/qa/typed_generic_static_trait_oracle.py --candidate PATH --reference PRIOR_PATH --llc LLVM_LLC`.
