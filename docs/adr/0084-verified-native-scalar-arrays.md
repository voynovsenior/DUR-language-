# ADR 0084: bounded fixed arrays in ordinary native IR

After the existing frontend rules, ordinary native emission can verify
one-dimensional arrays of 1–64 int, bool or float64 values. The supported
IR operations are literal construction in source order, by-value parameters
and results, local initialization and whole-array copying/assignment, and
element reads. Indexed writes originally used the checked AST; see
ADR 0089 for the later verified mutation operations. No aggregate comparison
semantics are introduced.

Array types record their exact width and scalar item type. Verification
checks every input to construction, requires an int index and an array,
and preserves array shape at writes, branch-stack joins, calls and returns.
The renderer calls the same checked index helper as the AST backend. It
evaluates the entire array operand before the index expression, performs
the bounds check afterwards, and preserves earlier arithmetic traps. No
additional statement, loop or entry tick is inserted.

To avoid moving a large value-copying frame to the block renderer, it is
eligible only if the total explicit array slots fit 512 element cells.
The sum covers locals and parameters, each block-entry operand payload,
and every array value created by a literal, local read or call result in
the verified graph. This is a conservative static renderer admission cap,
not an assertion about machine stack bytes or optimizer temporaries. Above
it, that function retains the checked AST and other functions can still
use IR. The sizing pass is linear in already verified graph/state. Array
construction additionally charges its item count in the existing compile-time
verifier work budget; scalar-only costs and runtime ticks are unchanged.

The deterministic frontend and deterministic IR still reject arrays. C ABI,
freestanding, VM and wire formats are unchanged. This bounded expansion
does not cover general aggregate semantics or close stable IR/resource gates.
