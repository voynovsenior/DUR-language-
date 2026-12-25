# TypeScript typed Morph export (experimental)

The supported typed IR8 profile can be emitted as an editable, strict
TypeScript ECMAScript module:

```sh
dur-genesis typed convert program.dur --to typescript --out program.mts
node /path/to/typescript/bin/tsc --strict --noEmitOnError --target ES2020 \
  --module NodeNext --moduleResolution NodeNext --declaration --outDir out program.mts
node --input-type=module -e 'import {dur_fn_main} from "./out/program.mjs"; console.log(dur_fn_main().toString())'
```

The alias --to ts produces identical bytes. Unlike the separately emitted
Node JavaScript standalone wrapper, this target is a **pure importable
module**, not an executable host-specific command line wrapper. It has no
Node imports or host type dependency. Users can compile ordinary typed
consumer .mts files with it and receive a .d.mts declaration file.

```ts
import { dur_fn_add, DurTrap, type DurTrapKind } from './program.mjs';
const result: bigint = dur_fn_add(9007199254740993n, 2n);
try { dur_fn_add(9223372036854775807n, 1n); }
catch (error: unknown) {
  if (!(error instanceof DurTrap)) throw error;
  const kind: DurTrapKind = error.kind;
  console.log(kind); // overflow
}
```

Every i64 parameter, return and intermediate binding is typed bigint;
every Bool is typed boolean. Runtime primitive and signed-range checks
remain in generated JavaScript even when a caller bypasses TypeScript
via any or plain JavaScript. Incorrect types/arity raise TypeError and
an out-of-range boundary BigInt raises RangeError. Arithmetic traps have
a typed discriminant DurTrapKind: overflow, division_by_zero, invalid_shift.
Division/remainder truncate toward zero; MIN / -1 and MIN % -1 both
trap. Signed shifts require 0..63, checked left overflow traps, right
shift is arithmetic. Signed bitwise BigInt operations retain i64 meaning.

The strict qualification compiles actual TypeScript (not Node's type
stripping), emits declarations, compiles a consumer, rejects incompatible
typed calls and runs the emitted ESM using real Node. It compares all
typed scalar instruction kinds and selected branch order against an
independent signed integer oracle and VM, including deliberate mutants.
Old C, Rust, Python, Go, JavaScript and C++ outputs and earlier wires are
compared byte-for-byte. The emitter does not parse TypeScript source or
claim arbitrary TypeScript import, browser operation, host budget
enforcement or machine proof.

## Reproduce compiler pin

The qualification pins the official npm typescript@5.9.3 package:

```sh
npm pack typescript@5.9.3 --ignore-scripts --registry=https://registry.npmjs.org
```

Archive SHA-256:
10e108c9cf7d5f2879053dff18515fb405abf2ccef63eaaf017d9c571687a1d3

Registry integrity:
sha512-jl1vZzPDinLr9eUt3J/t7V6FgNEw9QjvBPdysz9KfQDD41fQrC2Y4vKQdiaUpFT4bXlb1RHhLpp8wtm6M5TgSw==

After verifying the archive, extract the package in an isolated directory.
The launcher, shim and actual implementation hashes are independently
checked by tools/genesis/qa/acceptance55_typescript.py. The upstream
package includes the Apache-2.0 license and is not embedded in DUR.
