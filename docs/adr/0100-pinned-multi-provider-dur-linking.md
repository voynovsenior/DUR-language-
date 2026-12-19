# ADR 0100: checked multi-provider native DUR programs

`link-dur-many` links one scoped, deterministic scalar DUR program with
2–16 independently compiled provider ZIPs on Linux x86-64 GNU. Each binding
specifies the consumer's independently reviewed interface, the provider
namespace, the ZIP path and that ZIP's independently trusted SHA-256 pin.
The single-provider commands and artifact format are unchanged.

```sh
python3 tools/workspace/dur_provider.py link-dur-many \
  examples/separate_provider215/main-many.dur app \
  --provider examples/separate_provider215/math.duri calc math.zip "$MATH_PIN" \
  --provider examples/separate_provider215/scale.duri calc scale.zip "$SCALE_PIN" \
  --compiler ./dur-next
./app
```

Build both ZIPs with the corresponding provider `.dur` and `.duri` files
using `dur_provider.py build` (ADR 0090), and pass their returned pins from the
trusted producers. The example uses the same namespace and function name in
two modules; the exact ABI symbol includes the resolved module identity.
Duplicate module bindings and unexpected/duplicate symbols are errors, never
last-writer-wins. All existing direct imports, locked-graph admission when
present, and visibility rules remain active. Imported provider-body stand-ins
are not compiled as native functions.

For each provider the driver verifies the exact ZIP, checked contract,
member digests, and actual ELF inventory, then stages those bytes privately.
The compiler checks all bindings together and emits a canonical mapping of
module, namespace and expected ABI exports. The driver passes only those
symbols to retain all declared provider exports, even unused ones, and uses
GNU `nm` on the final executable to require that exact global provider
function inventory, with each expected symbol defined once. The combined
provider object bytes are limited to 64 MiB. The checked executable is
published without overwrite and is not run by the driver.

The command prints one canonical ASCII JSON record containing the binary pin
and exactly the sorted providers, their independently supplied archive pins,
contract/object pins and checked linked exports. It is local build evidence,
not a signature, and does not prove that a foreign toolchain, another host,
or an untrusted artifact producer is sound. The ABI and separate provider
fuel rules are unchanged. No general linker, effect authority or consensus
budget is added.
