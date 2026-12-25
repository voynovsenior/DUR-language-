# TypeScript source-only import (experimental)

`dur-genesis typed import-source input.mts --from typescript --out input.dur` (`ts` alias, `.ts` or `.mts`) imports explicitly annotated scalar TypeScript without executing the input. This is a conservative checked source fragment, not arbitrary TypeScript project conversion or use of the TypeScript compiler as a general parser.

```ts
export function bits(a:bigint,b:bigint):bigint { return ~a ^ b & 255n; }
export function main():bigint { return 42n; }
```

Top-level `function` declarations may use `export`, but each parameter and return must explicitly be `bigint` (signed i64 domain) or `boolean`. Root `const` / `let` declarations also require exact scalar annotations. Supported: canonical decimal `n`-suffixed BigInt literals representable in i64, bool literals, strict equality `===` and `!==`, same-domain comparisons, signed bitwise, direct acyclic scalar calls, root scalar writes/conditional joins, and terminal branches. Arithmetic/shifts require exact static witnesses of checked i64 semantics. The TypeScript BigInt runtime does not bound arithmetic; dynamic arithmetic is therefore deliberately refused instead of silently changing semantics. The existing JS precedence parser emits exact parenthesized normalized expressions before checked witness/type admission. TypeScript's ASI after `return` is refused; JS/Java import behavior unchanged.

No implicit/inferred/optional/default parameter or local types, Number, truthiness, coercion, loose equality, unions, generics, `any`, type assertions, objects, arrays, loops, exceptions, imports, callbacks, side effects, arbitrary TypeScript source/metadata migration or machine certification. Generated TypeScript exports are not automatically accepted as source imports. Input ASCII <=65536 bytes, <=8192 tokens, <=16 params, <=24 expression nesting, <=16 block nesting. The typed input domain is a contract, not a guarantee of runtime admission for arbitrary JavaScript callers.

Actual qualification uses pinned TypeScript 5.9.3 (`--strict --target ES2020 --module NodeNext --moduleResolution NodeNext --noEmitOnError`) + Node, original source and generated TypeScript, actual JS/C/Rust/Go/Python reexports and DUR VM, independent Python bigint oracle, intentional mutation, negative controls and prior source/wire/export byte equality. See `tools/genesis/qa/acceptance64_ts_import.py`; finite testing only.
