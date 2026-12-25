# JavaScript source-only import (experimental)

`dur-genesis typed import-source source.mjs --from javascript --out source.dur` (alias `js`, `.js` or `.mjs`) imports a deliberately narrow real JavaScript fragment without executing or evaluating the input. Canonical JSDoc comments declare the exact BigInt (signed i64 domain) / boolean function parameters in order, return type, and immutable or mutable root scalar locals. The comments are part of the import contract, not assertions that arbitrary JavaScript callers are type checked at runtime.

```js
/** @param {bigint} a @param {bigint} b @returns {bigint} */
function bits(a,b) { return ~a ^ b & 255n; }
/** @returns {bigint} */
function main() { return 42n; }
```

Supported: canonical decimal `n`-suffixed BigInt literals representable in i64, bool literals, explicitly typed `const` / `let` locals (`/** @type {bigint} */`), direct acyclic scalar calls, strict equality `===` and `!==`, same-domain comparisons, signed bitwise, pure bounded root assignments/conditional joins, and terminal `if/else` with explicit returns. Arithmetic and shifts are admitted only when exact static i64 witnesses establish representability/no trap; dynamic arithmetic is deliberately rejected since JavaScript BigInt does not share DUR's bounded arithmetic. A function that multiplies arbitrary BigInt input is not automatically equivalent to a checked DUR i64 function. JS precedence is parsed before normalization; no native JavaScript evaluation occurs during import. All normalized code passes the existing typed witness and actual DUR frontend. `return` with a line break is refused rather than altered by ASI. No silent Number, truthiness, implicit conversion, loose comparison, `>>>`, property access, arrays, loops, exceptions, callbacks, imports, global statements, generated export import, binary decompilation or arbitrary project migration. `@param` / `@returns` / `@type` syntax is canonical; unsupported comments/identifier forms can be rejected conservatively. Source input ASCII <=65536 bytes, <=8192 tokens, <=16 params, <=24 expression nesting, and <=16 block nesting. The prior IR8 wire and old importers/exporters remain unchanged.

See `examples/genesis/import_javascript_demo.mjs` and `tools/genesis/qa/acceptance61_js_import.py` for standalone Node original-vs-imported testing, independent Python bigint oracle, actual generated JS/C/Rust/Go/Python native reexports, VM observations, mutation, refusal and regression controls. No formal certification claim.
