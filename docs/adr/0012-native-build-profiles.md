# ADR: native build profiles for the Rust bootstrap backend

Status: accepted for 2.1.4-dev. This is a build-policy decision, not a change to DUR semantics.

Syntax: `dur-next build [--profile debug|speed|size] FILE OUTPUT`, and the same option immediately after `run`, `package build`, or `package run`. The output argument is absent for run. Without the option preserve the previous optimization level 1. Do not silently substitute a profile for an unknown name. Profiles are not options to `check`, `export-rust` or to the language itself.

* debug: Rust optimization level 0, full debug info; symbols are not stripped by the compiler.
* speed: level 3, no requested debug info.
* size: level s, no requested debug info, strip symbols. Keep debug for symbolized debugging. Platform linker behavior varies; binaries are not guaranteed smaller or faster on every program.

Use the same opt-level for direct rustc and the locked Cargo host backend, including dependencies in the generated Cargo build. Always enable overflow checks; do not make safe indexing, traps, metering, or accepted DUR syntax depend on the profile. A profile is not a target, an execution sandbox, or an ABI. No LLVM-vs-Cranelift speed comparison or cross-target support is implied. Exported Rust projects retain the existing default manifest; an explicit profile is a DUR CLI build option.

The bootstrap still compiles generated Rust: symbols refer to generated Rust, not DUR source locations. `build` publishes the executable alone; separate platform symbol files (e.g. MSVC PDB) are not packaged. Use `export-rust` followed by a debug Cargo build when those files are needed.
