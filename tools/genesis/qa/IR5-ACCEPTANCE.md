# Genesis: independent IR5 acceptance

```sh
cargo build --bin dur-genesis
python3 tools/genesis/qa/acceptance8.py target/debug/dur-genesis \
  --reference /path/to/phase7/dur-genesis
GENESIS_SENTINEL_DUR="$PWD/target/debug/dur-genesis" \
  python3 -m unittest discover -s tools/genesis/sentinel -p 'test*.py'
```

The previous compiler should be a separately built, frozen phase-7 executable
(commit 4cfd282e). All four old canonical wire profiles must match byte for byte.
The public CLI tests compare signed division and remainder against an arbitrary
precision integer oracle on a grid including MIN, MAX, positive and negative
values, and zero divisors. No floating point conversion or floor-division
semantics are used by the oracle. Distinct exceptional pairs, first-error
order, exact fuel, trace termination, lazy arms, conservative Shield cost, and
Time Machine navigation are checked. Foreign import tests parse only bounded
C and Rust, with known-invalid literals rejected and checked dynamic operation
traps exercised through the DUR VM, not by executing undefined C behavior.

The Sentinel test reuses a known-proof legacy Mach-O fixture returning 42,
but requires refusal for IR5 even when source replay and result agree. This
is evidence of a maintained proof boundary, not a division machine-code
proof. These checks do not certify arbitrary programs, full native binaries,
OS isolation, or execution on M5.
