# Explicit returned-value relations and exact first arithmetic trap contracts (Phase67)

The independent conditional L3 profile adds versioned
`dur3-explicit-outcome-contract-v3`. Existing v1/v2 input, query and receipt
formats and equivalence modes remain unchanged. V3 is explicitly L3 contract
mode only. Its argument assumptions consist of the existing interval/Bool
constraints and zero to four optional positional relations, with at least
one substantive assumption for an argument-bearing selected function and a
constructive nonvacuity witness plus actual solver SAT.

Return relation example: under unequal i64 arguments, check that a pure
minimum function returns without arithmetic trap and is no greater than
either argument:

```json
{
  "profile":"dur3-explicit-outcome-contract-v3",
  "preconditions":[null,null],
  "relations":[{"left":0,"op":"ne","right":1}],
  "postcondition":{"outcome":"returned","value":null,
                   "relations":[{"op":"le","arg":0},{"op":"le","arg":1}]}
}
```

A returned outcome may specify a fixed bound/Bool constraint and/or up to
four distinct relations comparing the return value (left operand) with an
original named-by-index parameter (right operand). The index must be a strict
JSON integer in the signature; same type required. Signed i64 supports
eq/ne/lt/le/gt/ge, Bool eq/ne only. No arbitrary expressions or SMT text.

Expected trap example for checked `x+1` under x = i64 MAX:

```json
{
  "profile":"dur3-explicit-outcome-contract-v3",
  "preconditions":[{"min":"9223372036854775807","max":"9223372036854775807"}],
  "relations":[],
  "postcondition":{"outcome":"trapped","kind":"overflow"}
}
```

Trap specifications admit only one exact first arithmetic trap category:
`overflow`, `division_by_zero`, or `invalid_shift`. Returning a value or
trapping with any other category violates the contract. The QF_BV query
negates the allowed outcome predicate after checking satisfiable assumptions.
The existing checked arithmetic, selected branch, eager local and pure-call
encoders preserve first-error ordering; no trap location, arbitrary
exception, fuel exhaustion, or CPU/OS fault is modeled. Concrete model
validation independently tests the expected outcome and original VM replay
before reporting FAILED. A model already satisfying the specified outcome
cannot be a checked counterexample. An expected trap proof does **not**
establish successful execution or general safety; the receipt explicitly
discloses outcome_contract and scope.

The whole bounded module contract checker also accepts these v3
argument-bearing contracts and a new explicit nullary outcome profile,
`dur3-nullary-outcome-contract-v2`, for no-argument functions:
`{"profile":"dur3-nullary-outcome-contract-v2","preconditions":[],"postcondition":{"outcome":"trapped","kind":"overflow"}}`.
Its precondition is true on the single empty input tuple. Module scope
explicitly distinguishes expected first trap from no-trap return contracts;
all existing bounded inventory and expansion limits remain unchanged.
A module VERIFIED report means every explicit contract holds, including
specified expected traps, not that every entry returns normally.

Tests use pinned Z3 and original DUR VM to prove checked addition and signed
division overflow, zero division, invalid shift, first trap through nested
calls/eager locals, return relation under ordered branch min, Bool relation,
and independent original VM return/trap-category mutants. Nullary main
expected overflow verifies even when the helper contract covers different
argument values; a wrong expected division-by-zero contract produces a
checked original-VM counterexample. No new certificate or source/native
verification claim; solver-relative bounded L3 proof only.
