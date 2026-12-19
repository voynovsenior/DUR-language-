# ADR 0090: separately built and pinned Linux scalar provider objects

DUR Next can produce a real, independently compiled ELF64 relocatable provider
object for Linux x86-64 GNU consumers. The provider is checked against the exact
canonical expected interface from ADR 0086, with the **same checked source
snapshot** passed to the freestanding scalar C ABI emitter. The provider C ABI
accepts `int64_t` and canonical `uint8_t` booleans and returns
`{int64_t value, int64_t status}`. Check status before using a result; failures carry a zero value. Only the
explicitly public functions export wrappers; checked private helpers are
internal. The existing narrower freestanding C ABI restrictions still apply.
Provider module identities are limited to 128 ASCII bytes.

Each export symbol encodes the namespace, module identity, function name and ordered
argument/result types. The verifier derives the expected symbol inventory
from the consumer's independently chosen interface. It checks the actual
bounded ELF object for x86-64, exact defined exports and no unresolved symbols
or dynamic/thread-local state. An object built for a different signature is
not accepted even if its function name and namespace are unchanged.

```sh
dur-next emit-interface providers/math.dur > math.duri
python3 tools/workspace/dur_provider.py build providers/math.dur math.duri math math.zip --compiler ./dur-next
python3 tools/workspace/dur_provider.py link math.duri math math.zip harness.c app \
  --artifact-pin "$TRUSTED_PRODUCER_PIN" --compiler ./dur-next
```

The build produces a stored deterministic ZIP with `module.duri`,
`module.h`, `module.o`, and `receipt.json`; it prints the exact SHA-256 pin.
The receipt records the target, namespace, provider and compiler byte pins,
and hashes of the checked contract, generated header and real object. The link
command requires the whole ZIP pin obtained independently from the trusted
producer. It checks that pin before inspecting the archive, checks the exact
expected interface and all member pins, and calls the native object verifier.
It then compiles the consumer C translation unit separately with `cc -c`
against the staged generated header and links it with the verified object.
It does not run the result. Publication never replaces existing output.

Use a trusted compiler, C toolchain, expected interface and artifact pin. These
are single-provider, source-built Linux x86-64 GNU artifacts, not arbitrary
ELF from an untrusted build. SHA-256 pins are byte identity, not signatures
or a substitute for trusting the producer. The recipe is reproducibly encoded
for fixed input/output bytes and tested against independent runs on the same
Rust toolchain. It does not pin the global Rust/LLVM/binutils/SDK installation,
promise portability to other platforms, or implement native separate linkage
for a DUR-language consumer. A C harness can include `module.h`; the
language-only consumer check remains available via ADR 0086.

For lower-level use, `dur-next build-interface-object PROVIDER EXPECTED
NAMESPACE OUTPUT_DIR` emits the raw members; `dur-next verify-interface-object
EXPECTED NAMESPACE OBJECT` checks the ELF/symbol inventory only and does not
replace the external artifact pin or typecheck the consumer.
