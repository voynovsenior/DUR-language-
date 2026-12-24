# Morph: Python 3 export

`dur-genesis convert INPUT.dur --to python --out example.py` exports a
validated IR1, IR2 or IR3 Genesis program as editable Python 3; no package
dependencies. Run `python3 example.py` (numeric result and newline on
success, or the same exit status and overflow diagnostic as C and Rust).

Generated functions are named `dur_fn_NAME`, preserving ASCII letters and
digits and escaping every other identifier byte as `_xx` (lowercase hex,
including underscores). Python callers must pass exact `int` values
within the signed i64 range; `bool`, floats, integer subclasses and
coercible objects are rejected with TypeError. Arithmetic overflow or
out-of-domain integers raise `DurOverflow`. Calls return a plain int;
unused arguments and initializers are evaluated/validated too.

Each arithmetic operation is checked before proceeding to the next,
including intermediate values that would algebraically cancel. Local
bindings and direct calls execute in IR order. Conditional arms are
separate Python blocks; untaken arms cannot throw arithmetic traps.
Only generated validated code is tested, not arbitrary supplied Python.

```sh
python3 tools/genesis/python/smoke.py --dur target/debug/dur-genesis
```

This is a scalar export, not arbitrary Python import or whole-program
semantic equivalence for all of DUR. Imported functions are not a
sandbox for untrusted Python callers who modify the module.
