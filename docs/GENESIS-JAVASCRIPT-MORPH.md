# JavaScript Node ESM typed Morph export (experimental)

The typed IR8 profile can be exported to an editable ECMAScript module:

```sh
dur-genesis typed convert program.dur --to javascript --out program.mjs
node program.mjs
```

The alias --to js is byte-identical. Use the .mjs extension and a Node
runtime supporting standard ECMAScript BigInt and ESM. The exported
functions can also be imported without invoking the entrypoint:

```js
import { dur_fn_add, DurTrap } from './program.mjs';
console.log(dur_fn_add(9007199254740993n, 2n)); // 9007199254740995n
try { dur_fn_add(9223372036854775807n, 1n); }
catch (error) {
  if (error instanceof DurTrap) console.log(error.kind); // overflow
  else throw error;
}
```

Only primitive BigInt represents i64 values. JS Number, Boolean coercion,
strings, boxed values and incorrect argument counts are rejected at every
function boundary. Primitive booleans alone represent Bool. A BigInt
outside signed 64-bit range is rejected as a boundary RangeError, not
coerced or truncated. Primitive arguments of wrong kind and wrong arity
raise TypeError. Arithmetic traps use the exported DurTrap class with a
stable kind field: overflow, division_by_zero, or invalid_shift. Division
and remainder truncate toward zero; MIN / -1 and MIN % -1 both trap;
shifts require 0..63, signed overflowing left shifts trap, and right shifts
are arithmetic. Bitwise operations keep signed two's-complement semantics
using BigInt. Comparisons are strict and Bool remains distinct.

The generated module exports the same deterministic dur_fn_ naming as
the four older targets (non-alphanumeric identifier bytes are escaped
as _hh). It preserves eager checked operation order, immutable root
bindings, bounded call graph and selected terminal/lazy branches.
A standalone invocation prints the decimal main return, or one
"DUR: arithmetic trap" message to stderr with exit status 1.

Only validated IR8 is accepted. This is JavaScript export, not arbitrary
JavaScript import, source reconstruction from edited foreign code, browser
runtime support, resource/fuel enforcement, or machine proof. Other
source constructs only participate after the existing compiler admits and
lowers them to the typed scalar profile. There is no new wire format or
legacy exporter change. Metadata-backed import remains restricted to its
existing four targets.

Independent finite qualification runs actual Node with BigInt inputs and
compares both the native module and reference VM to a Python integer
oracle, including arithmetic limits, sign, shifts, booleans, lazy traps,
selected branch calls and deliberately mutated output. The older C, Rust,
Python and Go output and IR bytes are checked exactly against the prior
compiler. Tests do not establish mathematical proof.
