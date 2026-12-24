# Trinity typed scalar IR8 finite differential harness

Run from the root of a trusted checkout:

```sh
python3 tools/genesis/trinity_ir8.py --dur target/debug/dur-genesis --go /path/to/official/go --report ir8-positive.json
python3 tools/genesis/trinity_ir8.py --dur target/debug/dur-genesis --go /path/to/official/go --negative-control --report ir8-negative.json
python3 -m unittest discover -s tools/genesis -p 'test_trinity_ir8.py'
```

`--rustc` and `--cc` accept explicit native compiler paths; `--llvm-bin` enables optional native LLVM (`opt`, `llc`) qualification on Linux x86_64/arm64 or macOS arm64. `--without-go` explicitly omits the native Go lane; it is not equivalent to full qualification. Executable Go uses a local offline environment, disables CGO and Go module/proxy resolution. A checked C11 compile (`-fsanitize=undefined -fno-sanitize-recover=all`) and checked Rust compile exercise native typed exported code; Python runs with `-I`.

The corpus is generated from a handwritten typed DUR fixture and an independent Python mathematical oracle: 1,584 signed-boundary and Boolean input vectors. Boolean values are compared by exact type and value (not Python's `True == 1`). VM source, canonical IR8, and structurally recovered source must preserve return type/value or the exact first trap category. Structural recovery ignores only source spans in function headers; it compares all signature, operand and control rows. Native C/Rust/Python/Go output exports are independently compiled/executed, with only the exact standalone entrypoint replaced by an index-selecting driver; helpers and generated function bodies remain unchanged. Native exporters expose one arithmetic trap status, not the VM's three distinct categories, so the oracle projects arithmetic failure accordingly. LLVM verifies the emitted module, generates a real host object, links and executes a C harness with the documented typed byte ABI; malformed Bool input (2/255), success output type, and no store on failure are checked before counting the lane.

Negative control deliberately removes the logical inversion in one exported source function. The independent original oracle and a separately calculated mutated oracle require exactly 245 changed vector indices, including dependent function calls and main, and no other mismatch. A matching negative control demonstrates the detector notices a deliberate semantic defect; it is not a successful equivalence claim for the mutated program.

The report includes the exact compiler SHA256, per-route checked count and discrepancy indices, recovery structure, expected trap/type counts, and `proof: false`. This tests only the finite fixture corpus and actual selected host tools. It does not claim general equivalence, verified machine code, source-only typed foreign import, other platforms, or coverage of unsupported typed features. No untrusted source is compiled or executed by this harness.
