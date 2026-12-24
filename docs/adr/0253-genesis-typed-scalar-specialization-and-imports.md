# ADR 0253 — explicit typed specialization, Python and Go imports

The IR8 typed source profile admits one unbounded type parameter on a
function with at least one directly annotated parameter. Every template
must have an explicit scalar call outside templates, e.g.
`select_value::<bool>(true)`. All calls to a given template must select the
same Bool or signed i64 type. Implicit calls, multiple types for one
template, template-to-template calls, unused templates, multiple type
parameters, traits/bounds/projections, mutation and other unsupported
constructs fail closed. Before any replacement, the original generic
program passes the ordinary generic type/ownership frontend. Then rewrite
only direct annotations and explicit call names, and re-check the entire
concrete program with the ordinary deterministic frontend. The IR8 wire
stores only concrete signatures and operations; no source template
recovery or generalized monomorphization claim.

Source-only typed Morph now admits separate restricted Python3 and Go
fragments, with pure explicitly typed Bool functions, immutable local
bindings, same-type equality, negation, terminal lazy returns and guards,
and a nullary signed i64 literal main. Python requires annotations and
strict four-space indent; `and/or` receive only Bool operands (not general
truthiness); Go requires package main, explicit bool annotations, exact
restricted LF semicolon rules, no effects, no unused local variables.
Python annotations specify the admitted input domain; the API does not
claim runtime enforcement of arbitrary Python. Go `func main() int64`
is a fragment signature, not a valid native entrypoint; actual host tests
rename it only in the trusted harness. No arbitrary Python/Go modules,
libraries, numeric arithmetic or native binary import.

Studio opens independently chosen files only, explicit source or exact
metadata mode and language, bounded regular snapshots, fixed compiler
arguments, separate read-only recovered DUR display, no automatic fallback,
execution or editor overwrite. The CLI's exact metadata path remains
separate and all four unchanged source+canonical IR pairs are admitted.
