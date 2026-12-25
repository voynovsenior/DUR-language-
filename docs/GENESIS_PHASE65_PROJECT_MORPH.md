# Editable locked typed project Morph (experimental)

Convert a previously locked, built `DURPROJECT 2` single-entry or `DURPROJECT 3` flat declaration-unit project to a real multi-file C11 or Rust project. The typed snapshot is admitted by the same IR8 frontend; no external package execution or generated code execution is performed by conversion.

```sh
dur-genesis typed project lock my-project
dur-genesis typed project build my-project
# Obtain the lock digest from the intended trusted baseline/review.
sha256sum my-project/dur.lock
# macOS: shasum -a 256 my-project/dur.lock
dur-genesis typed project convert my-project --to c --lock-sha256 HEX --into my-project-c
dur-genesis typed project convert my-project --to rust --lock-sha256 HEX --into my-project-rust
```

The command requires the independently supplied exact lowercase SHA-256 lock pin and byte-for-byte canonical built `project.durir` from the exact admitted source snapshot. It refuses dirty manifests/sources/locks/artifacts, missing build/lock, wrong pins, unsupported targets, ordinary final-component symlinks/reparse points, parent traversal and existing output paths. It never replaces existing output directories; failed writes attempt rollback of only files created by that invocation. Inherited DPM model is local and not a sandbox against hostile concurrent directory mutation or aliased parent paths. The original source project is read-only.

C11 output uses `dur_project.h` (shared checked helpers and prototypes), `dur_entry.c`, one `unit_NN_<source_stem>.c` per original declaration unit, an optional `unit_generated.c` for concrete specialization/continuation functions without an original declaration name, and a dependency-free Makefile. Build with `make` or the explicit `cc` command in the generated README. Rust uses `main.rs`, separate `unit_NN_<source_stem>.rs` modules, optional `unit_generated.rs`, and a dependency-free Cargo manifest with the source version. Build by `cargo build --offline --release` or the explicit `rustc` command. The generated entry executes the checked scalar main and uses existing target arithmetic trap contract (exit1 and message); the converter itself never runs this entry. Native C/Rust functions use the same validated emitter fragments as prior single-file export; project glue changes linkage/visibility only. Prior single-file exporter bytes and IR8 wire are unchanged.

`morph.json` contains exact source manifest/lock/IR hashes, source file hashes and half-open virtual-source byte ranges (entry first, one LF delimiter between listed units), concrete lowered function-to-target-unit mapping and exact IR8 terminal spans, and SHA-256 plus byte lengths of every generated output other than the manifest itself. Source names whose generic declaration is lowered away retain an empty target unit; generated functions have a separate explicit unit instead of invented source attribution. `source.durir`, `source.dur.lock` and `source.dur.project` are exact provenance sidecars. Original raw DUR source/comments are not included; IR recovery cannot reconstruct lost comments or original generic syntax. Exported code remains editable; changes invalidate recorded output hashes. This is not a certificate, formal equivalence proof, general multi-language package conversion, namespace import, dependency resolver, or arbitrary target project import.

Actual qualification uses both real native build systems (Make/C11, Cargo/Rust offline), separate C compilation units and Rust modules, checked arithmetic and selected traps, cross-file calls, bounded ranges/joins, generic generated helpers, independent finite Python oracle and DUR VM, intentional source and target edits, byte-for-byte provenance, deterministic reruns, and fail-closed negative controls. See `tools/genesis/qa/acceptance65_project_morph.py`.
