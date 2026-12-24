# Python source-only linear scalar writes (experimental)

The typed source fragment admits explicit initialized annotated root scalar
assignments:

```python
def main() -> int:
    x: int = 20
    saved: int = x
    x += 22
    x -= saved
    x *= 2
    x //= 2
    return x
```

Only already initialized scalar root locals may be assigned. Plain assignment
must preserve exact type (Bool versus signed i64 Int). Compound `+= -= *=
 //= %= <<= >>= &= |= ^=` are supported for Int. Each arithmetic intermediate
must be known and representable under both Python's arbitrary integers and
DUR checked i64 semantics. Python floor division/remainder must equal
DUR truncation; MIN/-1, division by zero, divergent mixed-sign nonexact
quotients/remainders, overshift and overflow are refused. Dynamic total
bitwise operations remain allowed; assigning a value with no witness clears
the previous fact. Reassigning an exact literal can restore that fact.
Read-only declarations stay immutable; only actually assigned scalar roots
are emitted mutable. The previously accepted immutable source/IR output
is unchanged for the tested fixtures.

Mutable parameters, untyped declarations, repeated annotated declarations,
tuple writes, branches with assignment, multiple targets, arbitrary
Python, numeric coercion and effects are still refused. This is a linear,
pure fragment and input is never executed by the importer.

## Reproduce

```sh
cargo test --locked --test genesis_typed_import_python --test genesis_typed_import_python_mutation -- --include-ignored
python3 tools/genesis/python_mutation_acceptance.py --candidate path/to/candidate/dur-genesis \
  --baseline path/to/previous/dur-genesis --rustc path/to/rustc --go path/to/go
```

The acceptance harness uses actual CPython on trusted test programs, three
VM routes (source/IR/recovered), controlled mutants, checked arithmetic edge
cases, native representative C/Rust/Go/Python reexports and byte-exact
legacy output. Ordinary tests are not a formal proof.

The historical acceptance31_python suite must be invoked with
`--candidate-supports-mutable-python` for this new candidate only, because
one previously rejected explicit-root plain assignment is now supported.
Omit that switch for old candidates.
