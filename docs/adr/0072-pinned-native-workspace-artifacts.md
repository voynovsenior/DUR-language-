# ADR 0072: bind native workspace artifacts to a lock and a compiler

`build-pinned DIR NEW.zip` builds the deterministic scalar native profile
at the existing speed optimization setting. It requires the user to
supply independently trusted exact SHA-256 pins for `dur.lock` and the
`dur-next` executable, written `sha256:<64 lowercase hex>`. It checks
the lock against the complete workspace and any pinned sources exactly
like `verify`, then stages those same checked source bytes. The selected
compiler runs from a private file containing the exact bytes that matched
its pin. No compiled output is executed during the build.

```sh
python3 tools/workspace/dur_workspace.py build-pinned examples/workspace214 native.zip \
  --compiler /path/to/dur-next --compiler-pin "$COMPILER_PIN" --lock-pin "$LOCK_PIN"
python3 tools/workspace/dur_workspace.py verify-build examples/workspace214 native.zip \
  --compiler-pin "$COMPILER_PIN" --lock-pin "$LOCK_PIN" --artifact-pin "$ARCHIVE_PIN"
```

The build prints the SHA-256 pin of the completed ZIP. Supply that pin from a
trusted channel to `verify-build`. The inputs to verification are the workspace,
the ZIP and the three pins; a compiler or linker is unnecessary in verification.
The command neither extracts nor runs the executable. It checks the complete
ZIP pin, the archive structure, the byte-for-byte lock and the canonical
receipt against the executable bytes and specified input pins.

The ZIP uses exactly three stored, sorted, binary members with fixed
timestamps and permissions: `dur.lock`, `dur.build.json`, and `program`
(`program.exe` on Windows). The JSON receipt stores the profile and output
name, size, and SHA-256 pin and binds it to the supplied compiler and lock pins.
It uses ASCII JSON sorted by key with compact separators and one final LF.
The executable is at most 64 MiB. Publication never overwrites an existing
destination; compilation failure or a mismatched pin leaves no final archive.

This binds inputs actually consumed by the packaged compiler to an artifact
recorded by this tool. It is not a signature or third-party attestation.
Verification cannot authenticate the compiler, archive producer, or pins:
obtain them independently and use only a trusted compiler/toolchain. It
does not pin the Rust compiler, native linker, SDK, target CPU, or system
environment. The archive is reproducibly encoded for given input and output
bytes; this alone does not assert independent machine-code reproducibility
on two hosts. It does not add separate-object compilation.
