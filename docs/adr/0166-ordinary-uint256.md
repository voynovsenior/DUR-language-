# ADR 0166 — Checked unsigned 256-bit values in ordinary sources

Status: 2.1.5 development; not a stable conformance claim.

Add ordinary `uint256` for explicitly typed literal contexts, locals,
function parameters, record fields and fixed arrays. A magnitude may cover
all 256 bits; a decimal or based literal outside that range is rejected
before emission. An ordinary uncontextualized literal still uses the
signed 64-bit typing rules. The type is unsigned: unary minus is not
admitted, right shift fills with zeros, and arithmetic traps on
overflow, invalid shifts or zero divisors.

Use the version-locked [ethnum 1.5.3 unsigned
type](https://docs.rs/ethnum/1.5.3/ethnum/struct.U256.html) for fixed-width
word arithmetic and integer conversions rather than introducing a new
arithmetic implementation. Left shifts validate both the count and
whether restoring the result recovers the original magnitude. Explicit
integer conversions retain range-checked `Result` outcomes. Both
ordinary checked AST lowering and verified native IR can use the typed
host arithmetic helper. There is no widening of consensus execution,
C ABI, direct bare scalar backends, cryptographic functionality, or
floating-point conversion support.

## Supplemental development cross-check

`tools/release/integer_width_oracle215.py` compares 220 independently
specified value, boundary, comparison, bitwise, shift and exact conversion
observations spanning eleven ordinary integer widths. The seed fixes the
witnesses. The runner executes each witness once with verified IR and once
with the ordinary checked AST; it audits the emitted Rust to ensure both
paths were exercised. The development matrix runs this check on its native
hosts. This does not constitute a frozen full-profile release receipt.
