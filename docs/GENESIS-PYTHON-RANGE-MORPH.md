# Python source-only literal range Morph slice (experimental)

The typed source fragment admits one bounded root Python builtin range loop
per function, with one or two canonical signed decimal i64 literals:

```python
def main() -> int:
    x: int = 0
    for i in range(1, 7):
        x += i
    x *= 2
    return x
```

The importer emits DUR's existing typed literal `for(int i in START..END)`.
Bounds are half-open with step +1. The actual iteration count is computed
without overflow in i128 and is limited to 32. The body must contain 1..16
assignment statements targeting already initialized annotated scalar roots.
The induction name is fresh, not assigned, and cannot be used or rebound
outside the loop body in that function. This matters because Python for
targets remain function locals after iteration, unlike DUR's local
range induction. Any other mention of the builtin name `range` in the
module is conservatively rejected when this loop profile is used; local or
global shadowing therefore cannot change the call's meaning.

Every selected iteration receives its own exact signed induction witness.
The original expression/body rendering must be identical across all
proof passes; operations remain in the emitted range, not folded away.
Root witness updates are propagated in iteration order, so a later
overflowing or floor-divergent operation is refused even if an earlier
iteration is safe. For empty/decreasing ranges the body still undergoes
conservative type and expression validation with an unknown induction
witness; its speculative stores are discarded. The existing typed IR8
range lowerer independently validates the generated source and enforces
the module loop limit. Empty-body calls are also refused by that lowerer.

No dynamic bounds, explicit step, loop-target rebinding, implicit
conversion, arbitrary iterable, break/continue, loop else, nested loops,
branch writes in body, local declarations in body, effects or arbitrary
Python. A terminal if return after a loop is supported by the existing
lowerer. The importer does not execute Python.

## Reproduce

```sh
cargo test --locked --test genesis_typed_import_python --test genesis_typed_import_python_mutation --test genesis_typed_import_python_joins --test genesis_typed_import_python_ranges -- --include-ignored
python3 tools/genesis/python_range_acceptance.py --candidate path/to/candidate/dur-genesis \
  --baseline path/to/previous/dur-genesis --rustc path/to/rustc --go path/to/go
```

Tests include native CPython, actual VM source/IR/recovered, structural
recovery, independent oracle and deliberate bitwise mutant, real C/Rust/Go/
Python reexports, signed endpoint and empty ranges, a 32-iteration example,
and refusal of shadowing, escaped induction and unsafe arithmetic.
Prior immutable, linear and conditional Python fixtures are checked for
byte-exact source and wire output. This is finite differential testing,
not proof.

When historical acceptance40 is run against a reference already supporting
Python conditional writes, use `--reference-supports-python-joins` to
compare exact prior joined source and IR, instead of requiring a historical
refusal. Older references keep the default checks. Earlier CLI harnesses
exclude the new range fixture; this harness includes their fixtures.
