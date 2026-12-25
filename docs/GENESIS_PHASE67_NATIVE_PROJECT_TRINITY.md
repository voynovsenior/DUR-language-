# Native project Trinity (finite differential, experimental)

Compare explicitly selected typed VM vectors against native executable code from a C11 or Rust project Morph export. Project Trinity verifies exact original source lock/build and entire clean target export first. It then builds **only the independently regenerated checked target modules**, never scripts/build files/edited target code from the provided directory. The trusted vector driver replaces only the generated standalone entry in a private scratch directory.

```sh
# Obtain compiler SHA-256 from the intended trusted executable.
sha256sum /usr/bin/cc
# For Rust select the actual toolchain rustc, not a rustup shim.
dur-genesis typed project trinity my-project --to c \
  --lock-sha256 ORIGINAL_LOCK_HEX --target-dir my-project-c \
  --vectors cases.dvt --compiler /usr/bin/cc --compiler-sha256 CC_HEX
```

`DURVECTORS 1` is the canonical vector-file profile (ASCII, explicit final LF, one function and zero or more canonical signed i64 decimal or `true`/`false` values per row, max64 rows and 16 args):

```text
DURVECTORS 1
main
sum 20 22
sum 9223372036854775807 1
choose true 42 17
```

The VM preflights every row with the bounded typed executor before any compiler launch. The selected compiler path must be absolute and resolve to a bounded **same-host Linux ELF64 executable** of the correct architecture (`ET_EXEC`/`ET_DYN`; no shell script). Its exact lowercase SHA-256 is checked before invoking it at its original toolchain path, and again after the compiler exits. The original toolchain location is needed for the loader, compiler data and linker; this is an observed executable pin, **not** an immutable compiler snapshot or pinned full toolchain. The caller explicitly trusts the selected compiler, host linker/runtime/sysroot/system utilities and OS loader. The compiled artifact must also be a bounded regular same-host Linux ELF executable before it can run. Its byte SHA-256 is recorded and rechecked after tests. Initial host support is Linux x86_64/aarch64; actual qualification here uses Linux x86_64 only. No macOS/Windows native claim.

A mode-0700 scratch directory holds regenerated module files plus the trusted driver. Compiler environment is cleared except fixed host PATH, scratch HOME/TMPDIR and C locale. No user project build scripts run; target project files and original source are never overwritten. Compiler launch has a 45-second bound; each native vector process has a 3-second bound; stdout/stderr are bounded to 128 KiB per pipe. On deadline, the Linux child process group is killed while the child is unreaped, then the direct child is killed/waited. Pipe deadline failures are refused. This is not a security sandbox against a malicious trusted compiler or host/concurrent file replacement; inherited DPM local concurrency model applies. The scratch directory is removed after completion, including compiled artifact; only receipt hashes remain.

Receipt `genesis-trinity-native-project-v1` statuses and exit codes: `MATCHED_TESTS` (0), `FAILED` (1; observed mismatch or malformed native output), `UNSUPPORTED` (2; invalid pin/integrity/vector, compile/launch/deadline/other incomplete execution). Each row reports typed VM and native result, original args, and match status. `compiler_invoked`, `compiler_pin_rechecked`, and `native_executed` distinguish preflight from actual execution; `compiler_snapshot:false` is explicit. `proof:false` always. Existing C/Rust Morph uses one **generic arithmetic trap** contract (exit1, exact stderr). VM retains exact overflow/division_by_zero/invalid_shift categories; the native result is `arithmetic_trap`, matched only at coarse arithmetic-trap class, not falsely equated at category level. A passing result means selected finite observations matched, not formal mathematical equivalence or machine-code verification.

`tools/genesis/qa/acceptance67_native_project_trinity.py` uses actual pinned C/Rust compilers, original and intentional source mutation, checked trap/value/Bool vectors, independent Python oracle, native coarse-trap matching, rejected invalid project/vector/pins/metadata, synthetic **real ELF** compiler controls delivering wrong native behavior, non-ELF artifact refusal, and executable-pin replacement refusal. It also checks prior IR and exporter bytes. No synthetic compiler is used for successful native qualification.
