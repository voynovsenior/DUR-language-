# Genesis IR5 experimental checkpoint

Parent `4cfd282e062f538f95de3aae9cb86aa5f9045201`. Linux x86-64, Rust 1.100.1, LLVM 19.1.7. Stationary final `dur-genesis` SHA256 `cffc6b72b869c6baef619eaa1debc8fbe2dfde8c8ee16f5e86a21d3b796c3d88`. Example `divrem_demo.dur` returned -32. Real Time Machine output showed `division_by_zero at quotient pc=2`, before `Div`, operands 7 and 0, no after snapshot. [ADR 0239](adr/0239-genesis-ir5-checked-div-rem.md).

| Test | Result |
| --- | --- |
| All focused Genesis Cargo integration groups | 62/62 across 19 binaries |
| Strict Clippy all targets | pass |
| Independent CLI acceptance vs exact IR4 baseline | 491/491 |
| Trinity, 726 inputs × eight actual execution paths | 5,808 observations, zero mismatches; 626 value inputs, 46 overflow inputs, 54 zero-divisor inputs, three structural roundtrips |
| Deliberate floor-division mutant | 496 expected mismatches on 62 inputs × eight routes, no unexpected |
| LLVM native x86-64 ABI check | 1,015 calls, 898 values, 117 expected arithmetic traps; failure leaves output unchanged |
| LLVM cross-generation | ARM64 Mach-O, ARM64 ELF, x86-64 ELF |
| ARM64 Linux QEMU probe on this phase's LLVM output | 8/8, not native macOS |
| Actual C/Rust/Python export cases | 45 outcomes, 33 values and 12 expected traps; C compiled with UBSan |
| IR1–4 compatibility sample | 4 wire / 12 source exports / 8 canonical imports / 12 LLVM texts byte-identical vs parent |
| Sentinel | 43/43; IR5 stays explicitly unverified |

No instruction is executed on an invalid divisor pair in the LLVM/C outputs; the VM distinguishes division by zero from overflow. These finite observations can overlap and are not universal proofs. No native M5 run or complete Genesis certification. Full CI is separate from this focused suite.
