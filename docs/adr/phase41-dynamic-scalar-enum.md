# Local dynamic scalar-payload enums (Phase41 bounded profile)

The original program is checked before flattening. An explicitly mutable,
concrete enum root initialized by one constructor may be followed by exactly
one if/else, each arm assigning a constructor, then a terminal exhaustive scalar
match. Function boundaries remain `int` / `bool`. At most eight scalar payload
slots total and the existing scalar join resource limits apply. Constructor
arguments only reference scalar parameters, literals and admitted scalar
operators/calls (no nominal escape, alias or short-circuit expression in this
profile). Match bindings cannot shadow the root or parameters.

Private, per-variant scalar slots preserve field types. Initial constructor
arguments are evaluated in written order even when overwritten. Inactive slots
receive non-observable typed defaults; branch assignments update only selected
payload slots and then the known variant tag. The original if condition executes
once; selected arguments execute once in written order. Terminal match dispatch
uses the generated private tag, and named patterns substitute only the selected
variant's slots. Inactive payloads cannot be observed. All source arms and call
edges remain type/graph checked; recursion and expanded resource limits fail
closed. The result uses the existing checked scalar join lowering. No wire/ABI
change, no dynamic ownership, payload reference, open variant, arbitrary IR
certification, or generic Result/Option claim. Recovery is equivalent scalar
source, not the original enum spelling. Fuel counts include ordinary generated
slot bindings, branch conditions and helper calls.

Reproduce: `dur-genesis typed run examples/genesis/typed_enum_dynamic.dur --function main --fuel 10000` returns 42;
`cargo test --test genesis_typed_enum_dynamic` exercises eager initial traps,
selected branch laziness, boundary results, recovery and invalid source cases.
