# Explicit relational argument preconditions (Phase64)

The existing `dur3-explicit-preconditions-v1` contract/query/receipt format
remains unchanged. The new `dur3-explicit-preconditions-v2` accepts all v1
constraints plus one to four positional argument relations conjoined with the
intervals/Bool constraints. Example L4 equivalence specification for a pure
function of two i64 arguments:

```json
{
  "profile": "dur3-explicit-preconditions-v2",
  "preconditions": [{"min":"0","max":"15"},{"min":"1","max":"16"}],
  "relations": [{"left":0,"op":"lt","right":1}]
}
```

This specifies 0 <= a0 <= 15, 1 <= a1 <= 16 and a0 < a1. L3 additionally
requires the same explicit return postcondition as v1. Argument indices are
strict JSON integers within the selected signature and distinct; no
self-comparisons, duplicate relations, mixed-type comparisons, arbitrary SMT,
or unbounded relational lists. Signed i64 comparisons are eq/ne/lt/le/gt/ge;
Bool relations are eq/ne only. Max selected arity remains four. Each valid
relation is explicitly rendered into a fixed signed bitvector or equality
SMT operator, never evaluated as user-supplied solver text.

## Constructive nonvacuity

For each i64 parameter, collect its lower interval endpoint or i64 MIN. Let
n be the number of i64 parameters (n<=4); use each such lower endpoint plus
0 through n-1 (excluding overflow) as candidate values. For Bool use both
values. Filter each candidate domain by its original interval/Bool constraint.
Enumerate at most 16^4 Cartesian assignments; check every relation directly.
No candidate means explicit UNSUPPORTED, never vacuous VERIFIED. Why the
candidate set suffices: for any satisfying assignment, partition the i64
parameters into equal-value groups ordered by that assignment. The greedy
lowest feasible value of each group is the maximum of its lower endpoints
and the preceding group's value +1. It is no greater than the group's value
in the original assignment, hence respects all upper endpoints. It is one
of the original lower endpoints plus at most n-1 units. All strict, nonstrict,
equality and inequality comparisons retain their truth values under this
order-preserving mapping. Bool choices are exhaustive. The implementation
also validates the witness again. Actual pinned Z3 independently checks
precondition SAT before the violation query; UNSAT verification is never
reported without both.

SAT violation models must satisfy each interval/Bool and all relations
independently before concrete interpretation and original pinned DUR VM
replay. A malformed or out-of-domain solver model yields UNKNOWN, not a
false failure. The exact raw/canonical spec and SMT query SHA remain bound
in the receipt; report discloses relation count. The existing conditional
receipt checker recomputes all evidence using caller-supplied inputs/pins.

Tests include signed extreme order witnesses, contradictory relations,
malformed types/index/operators and duplicate/overbound relation rejection,
400 fixed-seed bounded constraint instances checked against independent
Cartesian brute force, actual Z3 remainder identity x%y=x under
0<=x<y, division identity x/y=1 with x=y>0, Bool/ordered branch contracts,
and original VM-confirmed counterexamples for equality-at-zero division
trap and equality remainder. A forged solver model satisfying intervals but
violating a relation is refused before VM execution. Existing pure-tree,
call and immutable-binding admission and all proof/solver limits remain
unchanged. This is solver-relative scoped L3/L4 evidence; not a certificate,
general program verification, machine proof, source semantics proof, or
proof outside the explicit assumptions.
