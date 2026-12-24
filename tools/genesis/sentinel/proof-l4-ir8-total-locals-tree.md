# L4: bounded immutable total root bindings in scalar terminal trees

The optional independent profile `dur3-l4-ir8-scalar-total-local-terminal-tree-qfbv-z3-v1` extends the Phase37 tree verifier without changing its acceptance contract. Select a pure IR8 function of up to four i64/Bool inputs and precisely one i64/Bool result; nonselected main remains the exact trivial main. At least one side must contain a root binding and at least one normalized function must contain a branch. No loops, calls, aliases, effects or mutable locals.

The prefix can introduce up to eight sequential immutable bindings, each consuming exactly one whole correctly typed expression. Allowed initializer operations: arguments, constants, reads of earlier bindings, bitwise NOT/AND/OR/XOR, Bool NOT, same-type equality, and signed i64 comparisons. Every such expression is pure, terminating and total for every value of its typed inputs. By induction on slot number, substitution of each read by its initializer preserves its value; moving or dropping these computations cannot change the first trap. Unused trapping initializers are deliberately rejected, even if they happen to be total on particular inputs. The tail keeps the original checked operations in their original order. Each retained branch is rebound to the expansion boundary corresponding to its original target. Original and expanded function instruction counts are separately bounded by 128.

A checked counterexample requires a pinned solver SAT model, the inherited normalized concrete and actual VM matches, and *additional* actual original-IR replay for both sides on the same recorded VM hash. UNSAT is relative to the encoder, this trusted substitution pass and pinned solver, not a certificate. No claim about runtime cost, fuel, source mappings, traces or native machine code. A mismatched binary, unsupported initializer, malformed IR, missing evidence or inconclusive solver does not produce a verified claim.

Example integration after installing the three files next to the Phase37 profile:
```sh
GENESIS_SENTINEL_DUR=/absolute/path/dur-genesis \
GENESIS_SENTINEL_Z3_LIBRARY=/usr/lib/x86_64-linux-gnu/libz3.so.4 \
python3 -m unittest discover -s tools/genesis/sentinel -p test_verify_typed_total_local_tree_smt.py -v
```
