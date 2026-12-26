# Experimental editable Python project Morph and exact regeneration

`dur-genesis typed project convert DIR --to python --lock-sha256 HEX --into NEW_DIR` emits a dependency-free, editable Python project from an independently SHA-pinned checked DURPROJECT2/3 source, lock and canonical built IR8 artifact.

`dur-genesis typed project verify-morph DIR --to python --lock-sha256 HEX --target-dir EXPORTED_DIR` deterministically regenerates expected outputs from that trusted source/lock/build; it checks exact directory membership and bytes, including provenance. It never trusts a modified output manifest to bless edited code and never executes Python. The verification receipt indicates exact artifact integrity, not authentication or semantic equivalence proof.

The emitted checked scalar runtime is in dur_runtime.py. Original declaration units retain their individual indexed unit_XX_<stem>.py files, with separate unit_generated.py for concrete specialization/lowering helpers where needed. dur_project_link.py explicitly imports the concrete function symbols and maps calls across units. Functions performing calls use a function-local link import; consequently a declaration unit can be imported directly before the linker, and valid cross-module call dependencies do not introduce module-initialization circles. The actual scalar emitter provides exact signed i64 and Bool checks and trap behavior; only project-mode call qualification differs from single-file Python output.

Run from the exported directory with an installed compatible Python:

```sh
python3 -E -s -S -B dur_entry.py
```

The -B flag prevents bytecode caches so the exact artifact directory stays verifiable. The entry prints the i64 result or reports the generic arithmetic trap and exits 1. Python is not invoked during conversion or artifact verification. Native/project Trinity remains separately supported only for previously admitted C11/Rust/Go; this stage does not claim Python project Trinity or arbitrary Python dependency migration.

The output includes source.durir, source.dur.lock, source.dur.project and exact morph.json attribution/hashes. Existing/missing-parent destinations and target paths inside the source are refused for Python, and existing target files are never replaced. The new Python publication path consistently uses canonical source and destination parent, rechecking resolved directories before creation; this is ordinary static path validation, not a concurrent-filesystem guarantee. Editing a target unit is allowed but invalidates the original verification receipt. Actual finite CPython qualification covers standalone entry, terminal/branch/generic helpers, direct unit-first imports, cross-module call directions, exact i64/Bool type refusal, native arithmetic trap, deliberate source and target mutations, no-write integrity controls and exact historical C11/Rust/Go project artifacts/receipts and standalone scalar output bytes.
