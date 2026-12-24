# ADR 0239 — Genesis IR5 checked signed division and remainder

Status: experimental. The existing DUR 2.x execution and Genesis IR1–4 wire/output remain unchanged.

## Decision

Add `div` and `rem` (source `/`, `%`) to the checked i64 operand stack. Two operands consumed left then right; signed division truncates toward zero. Remainder follows the dividend's sign and uses the same quotient (`a - q*b`) in its valid domain. For both operations, a zero divisor produces `division_by_zero`; `i64::MIN / -1` and `i64::MIN % -1` trap as overflow. Operands are evaluated once in existing left-to-right order, and any earlier failure propagates before these checks. Charge one fuel for the executed op, including trap, with no after snapshot on failure. Lazy conditional arms remain lazy.

Use canonical `DURIR 5 i64-checked` iff any function has div or rem. No version relabeling, no changed encoding of previous profiles, no new control-flow or effect domain. The VM reports the structured trap distinction; Shield counts each as a binary op. Time Machine can display the new operations and trap. Existing target C/Rust/Python helpers/entrypoint outputs remain byte-identical for older profiles; IR5 executable exports use a generic arithmetic failure message, not an assertion that all failures are overflow. LLVM keeps existing status/out contract (status 1 for any arithmetic failure, output untouched). In LLVM, do not evaluate `sdiv`/`srem` until both exceptional pairs have been ruled out. C similarly guards before `/` and `%`; Rust uses checked primitives; Python computes the quotient using integer magnitudes, not float or floor division.

Foreign import remains bounded source-only; C equivalence applies to defined input executions, small signed 32-bit literal-only arithmetic must reject invalid operations; Rust requires explicitly checked methods. Sentinel does not certify IR5 machine code. Differential test evidence is finite, not a proof.
