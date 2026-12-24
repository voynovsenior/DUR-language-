# Genesis preview: macOS ARM64 test portability fix

## Observed failure

The native preview workflow for commit
`f401894` (run 51557599430) reached the Apple Silicon macOS runner but
job 159344585991 stopped in `tests/genesis_morph.rs:139:13`. The real C
compiler diagnosed this generated helper:

```text
sample.c:9:26: error: unused function 'dur_add' [-Werror,-Wunused-function]
```

The Linux job 159344586306 completed successfully (artifact 17756108604).
That run did not produce a macOS archive. A later successful macOS job,
not a cross-object or Linux test, is required to establish native release
readiness.

## Scope of the correction

Only the C compiler arguments of the Morph execution tests (IR1–3, IR4 and
IR5) change. Keep `-Wall -Wextra -Werror` and add
`-Wno-error=unused-function`. This downgrades the identified unused-function
warning, without silencing it. Other warnings enabled by the existing flags
remain errors. IR5 retains `-fsanitize=undefined` and
`-fno-sanitize-recover=all`, and the tests still compile and execute the real
exported programs and compare their results.

Do not conditionalize, change, or delete canonical generated C helpers merely
to satisfy this warning: exact byte-based sidecar export/import compatibility
would then need independent migration evidence. The compiler source and
generated helper source are unchanged in this correction.

## Independent host checks

On Linux x64 (GCC 14.2.0), a small test using the same flag sequence with an
unused function succeeded while emitting `-Wunused-function`. Adding an
unused variable caused a compilation failure with `-Werror=unused-variable`;
the unused-function diagnostic remained a warning. This demonstrates that
the warning exemption is specific on the checked host. It is not a claim
about a native Apple Clang run.

- Focused real Morph test groups: 6/6 passed (IR1–3, IR4 and IR5,
  including the existing undefined-behavior checks).
- Canonical C exports for all five shipped examples matched the independently
  retained phase-8 executable byte-for-byte, 5/5, using the current compiler.
- Packaging acceptance: 68/68 checks on the already-built phase-9 Linux
  release executable, including 38 exact extracted-package native smoke
  assertions. These checks are independent of the C-warning change.

## Remaining native verification

The macOS workflow requires `uname -m=arm64` and the pinned Rust host
`aarch64-apple-darwin` before building. It uses Apple-host C/Rust/Python
execution, then Homebrew LLVM 19 for relocatable targets and a native
`-dynamiclib`/ctypes ABI probe. The package builder and verifier require a
thin little-endian ARM64 Mach-O executable and a matching native host;
archive integrity checks are not a code signature. Reviewed these paths
for Linux-only assumptions; no additional concrete blocker was established
by the review.

This note does not assert availability of Homebrew LLVM 19, native Apple
Clang UBSan, successful linking/loading of the probe, or successful
execution on the new macOS runner. Those gates must pass in CI. Neither
this fix nor a passing preview package is a stable release, notarized Mac
application, or general machine-code certificate.

Additional independent Linux qualification: actual Clang 19.1.7 reproduced the
unused-function error with the original strict flags. With only
`-Wno-error=unused-function`, the same source compiled and returned -32;
an unrelated unused-variable remained fatal. All **62/62 focused Genesis
Cargo tests** passed with Clang 19.1.7 used as `cc`, including UBSan tests.
Also re-ran 1,354 IR4/IR5 native LLVM ABI calls and cross-linked both
ARM64 Mach-O objects with no unresolved symbols. This is Linux evidence,
not execution on Apple Silicon. The new CI rerun is still necessary.
