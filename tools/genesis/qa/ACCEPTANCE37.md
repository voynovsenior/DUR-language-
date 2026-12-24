# Phase40 independent payload and conditional Go checks

```sh
python3 tools/genesis/qa/acceptance37.py --dur CANDIDATE --reference PHASE39 --rustc RUSTC --go GO --report payload.json
python3 tools/genesis/qa/acceptance37_go.py --dur CANDIDATE --reference PHASE39 --rustc RUSTC --go GO --report go-join.json
python3 tools/genesis/qa/acceptance36.py --reference-supports-enums --candidate-supports-payload --dur CANDIDATE --reference PHASE39 --rustc RUSTC --go GO --report old-enum.json
python3 tools/genesis/qa/acceptance36_rust.py --reference-supports-rust-conditional --dur CANDIDATE --reference PHASE39 --rustc RUSTC --go GO --report old-rust.json
python3 -m unittest discover -s tools/genesis/qa -p test_acceptance37.py
```

Six enum declaration orders, two arm orders, four scalar constructor fields,
ignored fields and wildcard selection, selected scalar call, negative
controls, and signed integer boundary traps are evaluated independently.
Every reachable constructor call is checked for multiplicity, written
order, and early stop on first fault, for original source, canonical IR8,
and recovered source including exact trace and fuel. Representative
C/Rust/Go/CPython programs actually execute. Payload profile rejects
recursive calls even in erased arms and dead-arm calls generally; expanded
call cost and unsupported constructors/ABI/patterns are rejected using
normal compiler diagnostics with no output artifact. Fieldless prior
wire/exports remain byte identical.

The Go conditional profile is exercised by original Go and three VM paths
and actual four-language exports. Equal post-branch witnesses permit
checked arithmetic; conflicting witnesses or an unsafe unreachable arm
refuse. Compound bit clear and dynamic total bitwise assignments are
checked independently. Historical fieldless enum and Rust conditional
regressions have explicit capability flags. Exactly one prior payload
rejection fixture is now a positive test with original expected result,
all four actual exports, source/IR/recovered, and prior refusal or prior
wire equality. Defaults of historical gates are retained. Finite tests
do not establish general mathematical/machine-code correctness.
