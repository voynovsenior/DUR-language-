# DPM verified project and package logical slot budget

Adds optional `--slot-budget N` after `--budget N` for `typed project verify`,
`typed project run-verified`, `typed package verify` and `typed package
run-verified`. Existing external lock/package SHA-256 pin, canonical source,
lock and IR checks, fuel admission and no-clobber behavior are unchanged.

```
dur-genesis typed project verify DIR --lock-sha256 HEX --budget 100 --slot-budget 8
dur-genesis typed package run-verified FILE.durpkg --sha256 HEX --budget 100 --slot-budget 8
```

Verification admits the complete exact in-memory module and checks the static
live logical scalar slot bound before execution. Verify does not execute. Run
uses the same admitted module and actual VM counter; no re-read, untrusted
native execution, package extraction, writes or trace copies. Both optional
receipts report `slot_budget`, `max_live_scalar_slots`; run additionally reports
`peak_live_scalar_slots`. Absent flag preserves old JSON byte shape. Low static
cap, invalid decimal, wrong pin or insufficient fuel all refuse before VM
execution. The metric counts argument/operand/initialized local values across
active frames; not physical bytes, OS isolation or proof of arbitrary memory
safety. See [Shield scope](GENESIS-SHIELD-SCALAR-SLOTS.md).

Actual project/package test uses a three-frame caller with residual operand and
returns 43, bound8/observed peak8, cap7 refused. Both `dur` and `dur-genesis`
CLI entry points exercised; exact package/project and all input bytes unchanged
on verify/run/refusal. Earlier no-write, tamper, preexisting import, symlink,
framing, fuel and native controls retained.
