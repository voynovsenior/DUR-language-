# Genesis bounded multiple static traits

IR8 now accepts up to four independent named pure static scalar traits, each declaring one or two value methods and implemented for one or both of int/Bool. All methods must be explicitly selected somewhere in the admitted program; method sets must be complete, and original frontend signatures, effects and ownership checks run before erasing trait metadata into deterministic concrete function names. Cross-trait explicit calls are supported; recursion, inheritance, defaults, generic combinations, aggregate receivers, associated items, borrowed receivers and dynamic dispatch remain unsupported in this bounded profile.

Checked signed i64 behavior, including overflow, remains unchanged. Prior single-trait sources and IR encodings are preserved. No new IR wire opcode or runtime dispatch is introduced.

This does not complete the full language vision: generic specialization remains scalar-bounded in IR8, async flows and parallel workers are pure bounded jobs, and general closures, channel syntax, RAII and safe shared mutable concurrency are not provided by this feature.

Tests: `cargo test --locked --test genesis_typed_multi_trait --test genesis_typed_trait` and Linux x64 native independent VM/LLVM arithmetic oracle `python3 tools/genesis/qa/typed_multi_static_trait_oracle.py --candidate PATH --reference PRIOR_PATH --llc LLVM_LLC`.
