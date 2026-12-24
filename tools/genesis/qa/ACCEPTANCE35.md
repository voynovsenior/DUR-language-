# Phase38 independent acceptance

Run with actual candidate and immediately preceding Phase37 compiler:
```sh
python3 tools/genesis/qa/acceptance35.py --dur PATH --reference PRIOR --rustc RUSTC --go GO --report RESULT.json
python3 -m unittest discover -s tools/genesis/qa -p test_acceptance35.py
```

The Python checked integer oracle independently selects each of two or three
consecutive root branches. Separate modules respect the bounded expansion
budget. Tests execute the source, serialized IR8 and recovered DUR, compare
canonical structure, before-op trace and fuel, and check selected condition
and final helper call counts. Actual C/Rust/Go/CPython exports cover a
representative signed boundary subset. Overflow/trapping cases and the
last-branch arithmetic mutant are checked against the oracle.

Go explicit initialized mutable scalar locals use statically known checked
compound arithmetic, all signed bitwise variants including Go bit clear,
and dynamic total bitwise/assignment chains. Batches preserve the bounded
module size. Original Go executes through the pinned SDK and each imported
program executes via original DUR source, wire and recovered source.
Representative C/Rust/Python/Go reexports execute as actual programs.
Unsupported syntax and arithmetic refuse with exit 1, empty stdout, clean
DUR Genesis diagnostic prefix and no destination file. No rejected original
program is built. Tests make no general proof or native machine-code claim.

Historical acceptance33 and acceptance29_locals retain original rejection
semantics by default. Explicit flags admit only the known newly-supported
fixture, validate its original expected result, and check prior refusal
unless reference is also declared to support the new feature.

For the Phase37 regression profiles, use the same Phase37 reference and
`acceptance34.py --reference-supports-range` or
`acceptance34_rust.py --reference-supports-mutable-rust`. These preserve
the default historical prior-refusal behavior for older references while
checking exact previous canonical artifacts for an admitted prior profile.
