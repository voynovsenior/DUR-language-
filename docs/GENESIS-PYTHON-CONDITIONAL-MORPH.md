# Python source-only conditional Morph slice (experimental)

The typed source fragment admits nonterminal `if/else` with assignment-only
arms on explicitly annotated initialized scalar root locals:

```python
def choose(a: bool) -> int:
    x: int = 40
    if a:
        x += 2
    else:
        x = 42
    x *= 2
    return x
def main() -> int:
    return choose(True)
```

Both arms must be nonempty and contain only root writes at the exact
indentation. The pre-branch typed environment is cloned independently for
each arm. A known i64 witness is retained only when both branches produce
that identical fact. Unknown or branch-dependent values remain usable with
total typed bitwise operations but cannot be used for checked arithmetic
unless reestablished by an exact assignment. Both arms are conservatively
examined regardless of condition. Python floor division/remainder and all
other arithmetic guards remain unchanged; `//=` only renders as `/=` when
the prior checked gate proves Python and DUR agree. Only actual assigned
root declarations emit mutability.

No nested write joins, branch-local declarations, early returns inside
write arms, tuple/parameter writes, implicit conversions or arbitrary Python.
Existing terminal if return trees keep their established rendering. The
actual typed DUR join lowering enforces capture/function/sequential-join
bounds. Import does not execute Python.

## Reproduce

```sh
cargo test --locked --test genesis_typed_import_python --test genesis_typed_import_python_mutation --test genesis_typed_import_python_joins -- --include-ignored
python3 tools/genesis/python_join_acceptance.py --candidate path/to/candidate/dur-genesis \
  --baseline path/to/previous/dur-genesis --rustc path/to/rustc --go path/to/go
```

The acceptance harness uses trusted CPython programs, imported
source/IR/recovered VM routes, structural recovery, deliberate mutants,
representative C/Rust/Go/Python reexports, exact legacy source+wire bytes,
and fail-closed invalid cases. It is finite differential testing, not proof.

For historical acceptance38_python only, the new candidate requires
`--candidate-supports-python-joins` to replace the previously rejected
root-write fixture by an actual result check. When comparing against a
reference already supporting linear Python writes, also specify
`--reference-supports-mutable-python`, which verifies exact reference
source and IR instead of requiring a historical refusal. Older candidates
and references retain the default checks. The old linear CLI harness
excludes this new fixture only, while this phase's harness includes the
previous linear mutation fixture in compatibility checks.
