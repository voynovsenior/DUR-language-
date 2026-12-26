# Experimental pinned-interpreter Python project Trinity

The Python project route compares selected checked scalar execution vectors in the reference VM and an actually supplied Python interpreter:

```sh
dur-genesis typed project trinity DIR --to python \
  --lock-sha256 HEX --target-dir EXPORTED_DIR --vectors FILE \
  --interpreter /absolute/path/to/python3 --interpreter-sha256 HEX
```

This route currently requires a Linux x86_64 or aarch64 same-host ELF executable, exactly pinned by SHA-256. It asks for an interpreter, not a compiler. The selected executable and its host runtime/OS dependencies are trusted, not sandboxed. No native compiled artifact, arbitrary Python source migration, full program equivalence or mathematical proof is claimed.

Before any process invocation, the tool regenerates the entire original export from the independently pinned checked source/lock/build; verifies exact target membership and bytes; validates canonical bounded DURVECTORS1 (up to 64 rows) and executes the typed VM preflight; checks the absolute interpreter path and exact lowercase digest. It refuses scratch parents within source or exported project, including physical path aliases. Edited targets, forged receipts, malformed/unknown/ill-typed vectors, stale pins, symlink vector files and non-ELF interpreter files refuse before interpreter invocation.

The regenerated Python source modules and a bounded trusted vector driver are copied into a new private scratch directory. The supplied interpreter is invoked directly, not through a shell, with `-E -s -S -B`, clearing the environment to the restricted host process environment; each selected vector runs in a separate process with a deadline and bounded output pipes. Exact i64 and Bool values are compared, and generic Python arithmetic trap status is compared only with the VM arithmetic trap class. The interpreter file digest is rechecked after attempted execution; this is not an immutable executable snapshot. Regenerated scratch modules and driver must remain byte-identical with no added scratch member.

The receipt profile is `genesis-trinity-python-project-v1`. It includes independently verified lock/IR/morph manifest/vectors pins, interpreter SHA-256, canonical Python-source bundle pin (SHA-256 of sorted `DURPYPROJECT 1\n<name> <byte-length> <sha256>\n` rows for all regenerated .py modules), driver SHA-256, interpreter invocation/recheck markers, per-vector VM and interpreted results, `compiled_artifact:false` and `proof:false`. Status and process exit codes:

- MATCHED_TESTS (0): all selected complete observations agree.
- FAILED (1): at least one selected complete result differs.
- UNSUPPORTED (2): a prerequisite failed, execution was incomplete, interpreter pin or private scratch changed, or another explicit restriction applied.

Integrated qualification uses actual CPython execution with independently computed signed-i64 and Boolean results and coarse trap classes, ordinary wrong-pin no-write refusals, deterministic receipts, exact prior C11/Rust/Go native receipts and old source/IR/scalar/project artifact bytes. Additional isolated preflight controls were recorded separately; they are not counted as current integrated results. No external build system or untrusted target code is executed; the interpreter is an explicitly selected trusted dependency.
