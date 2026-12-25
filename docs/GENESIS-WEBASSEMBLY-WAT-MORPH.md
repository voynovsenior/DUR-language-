# WebAssembly text export (experimental)

The validated typed IR8 profile can be exported as editable WebAssembly
text (WAT), and compiled to actual WebAssembly with WABT:

```sh
dur-genesis typed convert program.dur --to wat --out program.wat
node /path/to/wabt/bin/wat2wasm program.wat -o program.wasm
node /path/to/wabt/bin/wasm-validate program.wasm
```

The alias --to webassembly produces the same **text**, not a binary.
This is a real import-free, memory-free Wasm scalar module; the host
loads the binary with its ordinary WebAssembly engine:

```js
import fs from 'node:fs';
const { instance } = await WebAssembly.instantiate(fs.readFileSync('program.wasm'));
const d = instance.exports;
console.log(d.dur_fn_main().toString());
```

The deterministic dur_fn_ naming is shared with the existing typed
Morph targets. Internal functions and trap state are not exported.
i64 parameters/results are Wasm i64, while Bool parameters/results are
canonical Wasm i32 zero or one (public wrappers reject other i32 values).
The host ABI requires already-canonical scalar values. In particular,
a JS caller should check typeof n === 'bigint' and the signed i64 range,
and map primitive false/true to 0/1 **before** calling Wasm exports.
WebAssembly itself may coerce host inputs to i64/i32 before the module
can inspect them; the module cannot recover or reject pre-conversion
host values it cannot observe. This is a raw Wasm ABI, not a JS
source-level exact-type boundary or automatic JS coercion protection.

Every public wrapper resets an internal trap code to zero. Generated
checked arithmetic failures set a code and execute unreachable, causing
the Wasm runtime to trap; callers can inspect dur_last_trap() after the
exception. The stable codes are:

- 0: no generated language/ABI trap recorded.
- 1: overflow.
- 2: division_by_zero.
- 3: invalid_shift.
- 4: invalid_bool (noncanonical i32 already received at the ABI).

The code survives a trapped call; the next public invocation resets it.
An unexpected engine trap after the wrapper starts can have code 0; it
is not mislabelled as a checked DUR error. A host argument-conversion
failure before entry does not run the reset and may leave an older code;
do not classify a pre-entry host error using this module state. The module is pure, with no imported callbacks,
memory, reentrant host accesses or shared threads. No caller trap state
is exported as a mutable global.

Wasm i64 add/sub/mul have defined wrapping bit semantics internally,
but their results are checked before returning to any DUR instruction.
Signed add/sub guards compare operand/result signs; multiplication checks
zero operands, the signed division exceptional cases and reversal of
the modular product. Division and remainder guard zero and MIN/-1
explicitly. Shift counts outside 0..63 are rejected; signed overflowing
left results fail an arithmetic-shift reversal test and right shifts
are signed. All supported typed IR operations are emitted in operand
stack order, including immutable binds, Bool comparisons, calls, lazy
branch selection and precise trap order.

Only validated IR8 is accepted. This is WAT export with independently
compiled and executed binaries, not arbitrary Wasm source/binary import,
browser ABI validation, general dynamic loops, deployable Wasm OS code,
fuel/host resource enforcement or machine proof.

## Reproduce the compiler pin

The qualification pins official WABT npm package wabt@1.0.39:
```sh
npm pack wabt@1.0.39 --ignore-scripts --registry=https://registry.npmjs.org
```
Archive SHA-256 a10d4f4b15b91de8ab2ccb4700ef12185736f0bc96ee809e53ab17f7ea743fd2
Registry integrity sha512-ba+dRL/75VQQY7RkU/CgriGbkoWAfS8TDyUlJfJhJ8KhtXgMl5dhNvoPNUcQ9IWRhW8u41glMSuZeTvsYq2rRg==
wat2wasm SHA-256 03a9d82d25f372d735eb8c8a27373012d3e7a072a4258f3f5a3a4bd004e4a703
wasm-validate SHA-256 ebf60c773058e955401dab4bb12a7413e3483091266f8a94bab7120446c62098

The upstream package includes Apache-2.0 licensing and is not embedded
in DUR. The gate compiles WAT with actual WABT, validates its binary,
executes the real Node WebAssembly engine and compares a signed-integer
oracle and VM, including mutants and prior exact output/wire bytes.
Finite testing is not general proof.
