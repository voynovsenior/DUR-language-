# ADR 0095: native DUR consumers of checked scalar provider objects

The Linux x86-64 GNU slice from ADR 0090 now links a **DUR** consumer, not a C
main. The consumer uses scoped imports and the deterministic integer/boolean
profile. The same canonical `.duri` contract checked against the trusted
pinned provider artifact supplies its imported signatures. For example:

```sh
python3 tools/workspace/dur_provider.py build examples/separate_provider215/math.dur \
  examples/separate_provider215/math.duri math math.zip --compiler ./dur-next
python3 tools/workspace/dur_provider.py link-dur examples/separate_provider215/math.duri \
  math math.zip examples/separate_provider215/main.dur app \
  --artifact-pin "$TRUSTED_PRODUCER_PIN" --compiler ./dur-next
./app
```

The Python driver checks and stages the exact pinned provider archive, the
canonical expected interface, the member digests, and the actual ELF target
and symbols. `dur-next emit-provider-consumer ENTRY EXPECTED NAMESPACE
NEW_DIR` then runs scoped name resolution, type, ownership, effect and
deterministic-profile checks and verifies consumer control flow. Every
provider binding is an explicit external function slot in the typed IR,
mapped by checked module identity, function name and signature to the exact
export name. Imported declarations used during source checking have no
lowered body and are never emitted as local implementations.

The driver compiles the generated bridge as a separate Rust library and the
verified consumer as the executable, linking the original independently
compiled provider ELF. The consumer code retains `forbid(unsafe_code)`. The
bridge uses one generated, auditable scalar `extern "C"` boundary in its
own crate; the rest of that crate denies unsafe code. It permits no pointers,
references, foreign layouts, callbacks or unpacking unbounded data. A static
assertion checks the result layout; bool arguments are passed as canonical
bytes and bool results are checked. Nonzero provider statuses and malformed
ABI results terminate the DUR program with a diagnostic instead of treating
the failure value as a valid result.

The provider uses its own per-call fuel in addition to the consumer's native
execution budget. This is not a shared consensus tariff, sandbox, or general
FFI. This slice is limited to one trusted provider bundle per consumer build,
the current pure scalar interface, and Linux x86-64 GNU. The source-only
emitter does not link or verify arbitrary raw objects; use the pinned driver
for that. The driver never runs the linked output and refuses overwrite.
