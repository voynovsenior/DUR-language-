# ADR 0205: checked updates and else-if chains in DUR3 source

Explicit transaction source accepts the adjacent operator spellings
`+=`, `-=`, `*=`, `/=` and `%=` for mutable signed integer state slots.
A named update `x op= expr;` is lowered exactly like `x = x op (expr);`:
the old slot value is read first, the right side is evaluated once, checked
arithmetic is performed, and only then is the staged slot written.
Immutable slots, read-only argument suffixes, and temporary locals remain
non-writable. Whitespace or a comment between the operator and `=` does not
form a compound assignment.

An `else if` tail is the equivalent of an `else` block containing an
`if`. Conditions are evaluated in order. Once a branch matches,
later conditions and their bodies are not evaluated. Each tail counts toward the same
source nesting limit as its explicitly nested equivalent.

There are no new bytecode instructions, state slots, or fuel prices.
Overflow, zero division and fuel exhaustion still roll back the entire
transaction. The older portable source commands do not acquire either form.

The development oracle `tools/release/dur3_shorthand_oracle215.py`
compares the two source forms' bytes and checks signed arithmetic with
independent Python integers on native Linux x64 and ARM64. It asserts
expected fuel exhaustion, true arithmetic traps, unmodified inputs and
exact successful output snapshots. This is development evidence, not a
stable acceptance receipt.
